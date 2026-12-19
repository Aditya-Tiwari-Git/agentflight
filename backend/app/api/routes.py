import secrets
from datetime import UTC, datetime
from uuid import uuid4

from agentflight.events import EventEnvelope, canonical_hash, canonical_json
from agentflight.redaction import redact
from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Agent, Branch, BranchOverride, Checkpoint, Event, Project, ReplayJob, Run
from app.schemas import (
    AgentCreate,
    BranchForkRequest,
    DemoRunRequest,
    EventBatchRequest,
    LiveContinuationRequest,
    LiveSessionRequest,
    ProjectCreate,
    RecordedReplayRequest,
    RunRegistration,
)
from app.security import (
    authorize_live_admin,
    live_sessions,
    rate_limiter,
    require_bootstrap,
    resolve_live_session,
    token_digest,
)
from app.services.branch_service import compare_branches
from app.services.byok_provider import OpenAICompatibleProvider, ProviderCallError
from app.services.event_sanitizer import sanitize_event
from app.services.event_store import store_event
from app.services.replay import ReplayRecording
from app.services.run_service import execute_demo, execute_recorded_replay
from app.settings import settings

router = APIRouter(prefix="/api/v1")
MAX_EVENTS_PER_RUN = 500
PLAYGROUND_PROJECT_ID = "00000000-0000-4000-8000-000000000001"
INVOICE_AGENT_ID = "00000000-0000-4000-8000-000000000002"


def _require_project_scope(request: Request, project_id: str) -> None:
    allowed_project = (
        project_id == PLAYGROUND_PROJECT_ID
        if settings.demo_mode
        else getattr(request.state, "project_id", None) == project_id
    )
    if not allowed_project:
        raise HTTPException(404, detail={"code": "resource_not_found"})


def _require_run_scope(session: Session, request: Request, run_id: str) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, detail={"code": "run_not_found"})
    _require_project_scope(request, run.project_id)
    return run


def _stored_run_fixture(session: Session, run: Run, branch_id: str) -> dict:
    branch = session.get(Branch, branch_id)
    if branch is None or branch.run_id != run.id:
        raise HTTPException(404, detail={"code": "branch_not_found"})
    rows = session.scalars(
        select(Event).where(Event.run_id == run.id, Event.branch_id == branch_id)
        .order_by(Event.sequence)
    ).all()
    events = [EventEnvelope(
        event_id=event.id, schema_version=event.schema_version,
        run_id=event.run_id, branch_id=event.branch_id, sequence=event.sequence,
        trace_id=event.trace_id, span_id=event.span_id,
        parent_span_id=event.parent_span_id, event_type=event.event_type,
        node_name=event.node_name, timestamp=event.occurred_at,
        payload=event.payload, redaction_applied=event.redaction_applied,
        payload_hash=event.payload_hash,
    ).model_dump(mode="json") for event in rows]
    completion = next((event for event in reversed(events)
                       if event["event_type"] == "run.completed"), None)
    if completion is None:
        raise HTTPException(409, detail={"code": "source_run_not_completed"})
    state = completion["payload"].get("final_state")
    if not isinstance(state, dict):
        raise HTTPException(409, detail={"code": "source_run_state_missing"})
    recordings = []
    for call in state.get("tool_calls", []):
        try:
            recording = ReplayRecording.model_validate({
                "kind": call["kind"], "provider": call["provider"],
                "operation": call["operation"], "graph_revision": call["graph_revision"],
                "span_context": call["span_context"], "occurrence": call["occurrence"],
                "request": call["request"], "fingerprint": call["fingerprint"],
                "response": call["response"], "response_hash": call["response_hash"],
            })
        except (KeyError, ValidationError) as exc:
            raise HTTPException(
                409, detail={"code": "recording_corrupt_or_redacted"}
            ) from exc
        if not any(item.fingerprint == recording.fingerprint for item in recordings):
            recordings.append(recording)
    return {
        "id": run.id, "branch_id": branch_id, "trace_id": run.trace_id,
        "events": events, "recordings": [item.model_dump(mode="json") for item in recordings],
        "final_state": state,
    }


def _require_self_host_ingestion() -> None:
    if settings.demo_mode:
        raise HTTPException(
            status_code=403,
            detail={"code": "sdk_ingestion_disabled_in_demo_mode"},
        )


def _ensure_demo_workspace(session: Session) -> tuple[Project, Agent]:
    project = session.get(Project, PLAYGROUND_PROJECT_ID)
    if project is None:
        project = Project(id=PLAYGROUND_PROJECT_ID, name="Synthetic Playground")
        session.add(project)
        session.flush()
    agent = session.get(Agent, INVOICE_AGENT_ID)
    if agent is None:
        agent = Agent(
            id=INVOICE_AGENT_ID,
            project_id=project.id,
            name="Invoice Assistant",
        )
        session.add(agent)
        session.flush()
    return project, agent


def persist_run(run_data: dict) -> None:
    """Persist the built-in synthetic capture and its checkpoints atomically."""
    with SessionLocal() as session:
        project, agent = _ensure_demo_workspace(session)
        run = Run(
            id=run_data["id"],
            project_id=project.id,
            agent_id=agent.id,
            trace_id=run_data["trace_id"],
            status=run_data["status"],
            final_output=run_data["final_output"],
        )
        session.add(run)
        session.flush()
        session.add(Branch(id=run_data["branch_id"], run_id=run_data["id"], mode="capture"))
        session.flush()
        for raw_event in run_data["events"]:
            store_event(session, EventEnvelope.model_validate(raw_event))
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail={"code": "duplicate_run"},
            ) from exc


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, request: Request):
    _require_self_host_ingestion()
    require_bootstrap(request)
    api_key = f"af_proj_{secrets.token_urlsafe(32)}"
    with SessionLocal() as session:
        project = Project(name=payload.name, api_key_hash=token_digest(api_key))
        session.add(project)
        session.flush()
        result = {"id": str(project.id), "name": project.name, "api_key": api_key}
        session.commit()
    return result


@router.post("/agents", status_code=status.HTTP_201_CREATED)
def create_agent(payload: AgentCreate, request: Request):
    _require_self_host_ingestion()
    with SessionLocal() as session:
        project = session.get(Project, str(payload.project_id))
        if project is None:
            raise HTTPException(status_code=404, detail={"code": "project_not_found"})
        _require_project_scope(request, project.id)
        agent = Agent(
            project_id=project.id,
            name=payload.name,
            framework=payload.framework,
        )
        session.add(agent)
        session.flush()
        result = {
            "id": str(agent.id),
            "project_id": str(agent.project_id),
            "name": agent.name,
            "framework": agent.framework,
        }
        session.commit()
    return result


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def register_run(payload: RunRegistration, request: Request):
    _require_self_host_ingestion()
    branch_id = payload.branch_id or f"{payload.id}:main"
    with SessionLocal() as session:
        project = session.get(Project, str(payload.project_id))
        agent = session.get(Agent, str(payload.agent_id))
        _require_project_scope(request, str(payload.project_id))
        if project is None or agent is None or agent.project_id != str(payload.project_id):
            raise HTTPException(status_code=404, detail={"code": "project_or_agent_not_found"})
        run = Run(
            id=payload.id,
            project_id=project.id,
            agent_id=agent.id,
            trace_id=payload.trace_id,
            status="running",
            started_at=payload.started_at or datetime.now(UTC),
            final_output={},
        )
        session.add(run)
        session.flush()
        session.add(Branch(id=branch_id, run_id=payload.id, mode="capture"))
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail={"code": "run_already_registered"}) from exc
    return {
        "id": run.id,
        "branch_id": branch_id,
        "trace_id": run.trace_id,
        "status": run.status,
    }


@router.post("/runs/{run_id}/events", status_code=status.HTTP_202_ACCEPTED)
def ingest_events(run_id: str, payload: EventBatchRequest, request: Request):
    _require_self_host_ingestion()
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        session.refresh(run, with_for_update=True)

        events = [sanitize_event(event) for event in payload.events]
        branch_id = events[0].branch_id
        branch = session.get(Branch, branch_id)
        if branch is None or branch.run_id != run_id:
            raise HTTPException(status_code=404, detail={"code": "branch_not_found"})
        if any(event.run_id != run_id for event in events):
            raise HTTPException(status_code=422, detail={"code": "event_run_id_mismatch"})
        if any(event.branch_id != branch_id for event in events):
            raise HTTPException(status_code=422, detail={"code": "event_branch_id_mismatch"})
        if any(event.trace_id != run.trace_id for event in events):
            raise HTTPException(status_code=422, detail={"code": "event_trace_id_mismatch"})

        unseen: list[EventEnvelope] = []
        duplicate_count = 0
        for envelope in events:
            current = session.get(Event, envelope.event_id)
            sequence_match = session.scalar(
                select(Event).where(
                    Event.run_id == run_id,
                    Event.branch_id == branch_id,
                    Event.sequence == envelope.sequence,
                )
            )
            if current is None and sequence_match is None:
                unseen.append(envelope)
                continue
            if (
                current is not None
                and sequence_match is not None
                and current.id == envelope.event_id
                and current.event_type == envelope.event_type
                and current.node_name == envelope.node_name
                and current.trace_id == envelope.trace_id
                and current.span_id == envelope.span_id
                and current.parent_span_id == envelope.parent_span_id
                and current.payload_hash == envelope.payload_hash
                and current.redaction_applied == envelope.redaction_applied
                and current.schema_version == envelope.schema_version
                and current.occurred_at == envelope.timestamp
            ):
                duplicate_count += 1
                continue
            raise HTTPException(
                status_code=409,
                detail={"code": "event_identity_conflict", "sequence": envelope.sequence},
            )

        if unseen and run.status != "running":
            raise HTTPException(status_code=409, detail={"code": "run_is_terminal"})
        max_sequence = session.scalar(
            select(func.max(Event.sequence)).where(
                Event.run_id == run_id,
                Event.branch_id == branch_id,
            )
        ) or 0
        if max_sequence + len(unseen) > MAX_EVENTS_PER_RUN:
            raise HTTPException(status_code=413, detail={"code": "event_limit_exceeded"})
        for expected, envelope in enumerate(unseen, start=max_sequence + 1):
            if envelope.sequence != expected:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "event_sequence_gap", "expected": expected},
                )
            store_event(session, envelope)

        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail={"code": "event_conflict"}) from exc

    return {
        "run_id": run_id,
        "branch_id": branch_id,
        "accepted": len(unseen),
        "duplicates": duplicate_count,
        "last_sequence": events[-1].sequence,
        "idempotency": "event_id_and_canonical_envelope_hash",
    }


@router.post("/demo/runs", status_code=status.HTTP_201_CREATED)
def create_demo_run(request: DemoRunRequest):
    """Execute and persist the bounded synthetic invoice graph without model calls."""
    run = execute_demo(request.customer_id, request.question)
    if len(run["events"]) > MAX_EVENTS_PER_RUN:
        raise HTTPException(status_code=413, detail={"code": "event_limit_exceeded"})
    persist_run(run)
    return {key: value for key, value in run.items() if key != "events"} | {
        "event_count": len(run["events"])
    }


@router.get("/runs")
def list_runs(
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    with SessionLocal() as session:
        query = select(Run).order_by(Run.started_at.desc())
        project_id = (
            PLAYGROUND_PROJECT_ID if settings.demo_mode else request.state.project_id
        )
        query = query.where(Run.project_id == project_id)
        rows = session.scalars(query.offset(offset).limit(limit)).all()
        items = []
        for run in rows:
            event_count = session.scalar(
                select(func.count()).select_from(Event).where(Event.run_id == run.id)
            )
            items.append({
                "id": run.id,
                "status": run.status,
                "trace_id": run.trace_id,
                "started_at": run.started_at,
                "event_count": event_count or 0,
                "final_output": run.final_output,
            })
        count_query = select(func.count()).select_from(Run)
        count_query = count_query.where(Run.project_id == project_id)
        total = session.scalar(count_query) or 0
    return {"items": items, "offset": offset, "limit": limit, "total": total}


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request):
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        return {
            "id": run.id,
            "project_id": str(run.project_id),
            "agent_id": str(run.agent_id),
            "trace_id": run.trace_id,
            "status": run.status,
            "started_at": run.started_at,
            "final_output": run.final_output,
        }


@router.get("/runs/{run_id}/timeline")
def get_timeline(
    run_id: str,
    request: Request,
    branch_id: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        selected_branch = branch_id or f"{run_id}:main"
        branch = session.get(Branch, selected_branch)
        if branch is None or branch.run_id != run_id:
            raise HTTPException(status_code=404, detail={"code": "branch_not_found"})
        query = select(Event).where(
            Event.run_id == run_id,
            Event.branch_id == selected_branch,
        )
        events = session.scalars(
            query.order_by(Event.sequence).offset(offset).limit(limit)
        ).all()
        total = session.scalar(
            select(func.count()).select_from(Event).where(
                Event.run_id == run_id,
                Event.branch_id == selected_branch,
            )
        ) or 0
        event_items = [
            EventEnvelope(
                event_id=event.id,
                schema_version=event.schema_version,
                run_id=event.run_id,
                branch_id=event.branch_id,
                sequence=event.sequence,
                trace_id=event.trace_id,
                span_id=event.span_id,
                parent_span_id=event.parent_span_id,
                event_type=event.event_type,
                node_name=event.node_name,
                timestamp=event.occurred_at,
                payload=event.payload,
                redaction_applied=event.redaction_applied,
                payload_hash=event.payload_hash,
            ).model_dump(mode="json")
            for event in events
        ]
    return {
        "run_id": run_id,
        "branch_id": selected_branch,
        "trace_id": run.trace_id,
        "offset": offset,
        "limit": limit,
        "total": total,
        "next_offset": offset + len(event_items) if offset + len(event_items) < total else None,
        "events": event_items,
    }


@router.get("/events/{event_id}")
def get_event(event_id: str, request: Request):
    with SessionLocal() as session:
        event = session.get(Event, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail={"code": "event_not_found"})
        _require_run_scope(session, request, event.run_id)
        envelope = EventEnvelope(
            event_id=event.id,
            schema_version=event.schema_version,
            run_id=event.run_id,
            branch_id=event.branch_id,
            sequence=event.sequence,
            trace_id=event.trace_id,
            span_id=event.span_id,
            parent_span_id=event.parent_span_id,
            event_type=event.event_type,
            node_name=event.node_name,
            timestamp=event.occurred_at,
            payload=event.payload,
            redaction_applied=event.redaction_applied,
            payload_hash=event.payload_hash,
        )
        return envelope.model_dump(mode="json")


@router.get("/runs/{run_id}/checkpoints")
def list_checkpoints(
    run_id: str,
    request: Request,
    branch_id: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    with SessionLocal() as session:
        _require_run_scope(session, request, run_id)
        selected_branch = branch_id or f"{run_id}:main"
        branch = session.get(Branch, selected_branch)
        if branch is None or branch.run_id != run_id:
            raise HTTPException(status_code=404, detail={"code": "branch_not_found"})
        checkpoints = session.scalars(
            select(Checkpoint)
            .where(Checkpoint.run_id == run_id, Checkpoint.branch_id == selected_branch)
            .order_by(Checkpoint.event_sequence)
            .offset(offset)
            .limit(limit)
        ).all()
        total = session.scalar(
            select(func.count()).select_from(Checkpoint).where(
                Checkpoint.run_id == run_id,
                Checkpoint.branch_id == selected_branch,
            )
        ) or 0
        items = [
            {
                "checkpoint_id": item.id,
                "event_sequence": item.event_sequence,
                "graph_revision": item.graph_revision,
                "serializer_version": item.serializer_version,
                "pending_node": item.pending_node,
                "state": item.state,
                "state_hash": item.state_hash,
            }
            for item in checkpoints
        ]
    return {"items": items, "offset": offset, "limit": limit, "total": total}


@router.post("/runs/{run_id}/replays")
def replay_run(run_id: str, payload: RecordedReplayRequest, request: Request):
    """Re-execute the supported graph from captured responses, with no provider fallback."""
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        branch_id = payload.branch_id or f"{run_id}:main"
        source = _stored_run_fixture(session, run, branch_id)
        input_event = next((event for event in source["events"]
                            if event["event_type"] == "run.started"), None)
        if input_event is None:
            raise HTTPException(409, detail={"code": "run_input_missing"})
        initial = input_event["payload"].get("input")
        if not isinstance(initial, dict):
            raise HTTPException(409, detail={"code": "run_input_invalid"})
        checkpoint = None
        if payload.checkpoint_id:
            checkpoint_row = session.get(Checkpoint, payload.checkpoint_id)
            if (
                checkpoint_row is None
                or checkpoint_row.run_id != run_id
                or checkpoint_row.branch_id != branch_id
            ):
                raise HTTPException(404, detail={"code": "checkpoint_not_found"})
            checkpoint = {
                "checkpoint_id": checkpoint_row.id,
                "graph_revision": checkpoint_row.graph_revision,
                "serializer_version": checkpoint_row.serializer_version,
                "pending_node": checkpoint_row.pending_node,
                "state": checkpoint_row.state,
                "state_hash": checkpoint_row.state_hash,
            }
    try:
        replay = execute_recorded_replay(
            customer_id=initial.get("customer_id", "C-104"),
            question=initial.get("question", ""), recordings=source["recordings"],
            checkpoint=checkpoint,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(
            409, detail={"code": "recorded_replay_failed", "message": str(exc)}
        ) from exc
    expected_hash = canonical_hash(source["final_state"])
    return {
        "run_id": run_id, "branch_id": branch_id, "mode": replay["status"],
        "status": "completed", "event_count": len(replay["events"]),
        "final_state_hash": replay["final_state_hash"],
        "expected_final_state_hash": expected_hash,
        "state_hash_matches": replay["final_state_hash"] == expected_hash,
        "final_output": {
            key: replay["final_state"].get(key)
            for key in ("answer", "selected_invoice", "payment_status")
        },
    }


@router.get("/runs/{run_id}/branches")
def list_run_branches(run_id: str, request: Request):
    with SessionLocal() as session:
        _require_run_scope(session, request, run_id)
        branches = session.scalars(
            select(Branch).where(Branch.run_id == run_id).order_by(Branch.id)
        ).all()
        jobs = session.scalars(
            select(ReplayJob).where(ReplayJob.job_type == "invoice_branch")
        ).all()
        branch_jobs = {job.payload.get("branch_id"): job for job in jobs}
        items = []
        for branch in branches:
            job = branch_jobs.get(branch.id)
            items.append({
                "id": branch.id, "run_id": branch.run_id,
                "parent_branch_id": branch.parent_branch_id,
                "fork_event_id": branch.fork_event_id,
                "fork_checkpoint_id": branch.fork_checkpoint_id,
                "mode": branch.mode,
                "job_id": job.id if job else None,
                "job_status": job.status if job else None,
                "final_output": (job.result or {}).get("final_output") if job else None,
            })
    return {"items": items}


@router.post("/runs/{run_id}/branches", status_code=status.HTTP_202_ACCEPTED)
def create_branch(run_id: str, payload: BranchForkRequest, request: Request):
    """Queue a bounded checkpoint fork with exactly one typed invoice-result override."""
    branch_id = f"{run_id}:branch_{uuid4().hex[:8]}"
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        checkpoint = session.get(Checkpoint, payload.checkpoint_id)
        if checkpoint is None or checkpoint.run_id != run_id:
            raise HTTPException(404, detail={"code": "checkpoint_not_found"})
        source_branch = session.get(Branch, checkpoint.branch_id)
        if source_branch is None:
            raise HTTPException(404, detail={"code": "branch_not_found"})
        fixture = _stored_run_fixture(session, run, source_branch.id)
        target = next((item for item in fixture["recordings"]
                       if item["operation"] == payload.target_operation
                       and item["span_context"] == "get_invoices"), None)
        if target is None:
            raise HTTPException(409, detail={"code": "tool_recording_not_found"})
        override_value = [item.model_dump(mode="json") for item in payload.replacement]
        idempotency_key = canonical_hash({
            "job_type": "invoice_branch", "run_id": run_id,
            "checkpoint_id": payload.checkpoint_id,
            "target_fingerprint": target["fingerprint"],
            "replacement": override_value,
        })
        existing_job = session.scalar(select(ReplayJob).where(
            ReplayJob.idempotency_key == idempotency_key,
        ))
        if existing_job is not None:
            return {
                "run_id": run_id, "branch_id": existing_job.payload["branch_id"],
                "job_id": existing_job.id, "status": existing_job.status,
                "mode": "branch_replay", "fork_checkpoint_id": payload.checkpoint_id,
            }
        fork_event = session.scalar(select(Event).where(
            Event.run_id == run_id, Event.branch_id == checkpoint.branch_id,
            Event.sequence == checkpoint.event_sequence,
        ))
        branch = Branch(
            id=branch_id, run_id=run_id, parent_branch_id=checkpoint.branch_id,
            fork_event_id=fork_event.id if fork_event else None,
            fork_checkpoint_id=checkpoint.id, mode="branch_replay",
        )
        session.add(branch)
        session.flush()
        session.add(BranchOverride(
            branch_id=branch_id, target_fingerprint=target["fingerprint"],
            replacement=override_value,
            replacement_hash=canonical_hash(override_value),
        ))
        job = ReplayJob(
            job_type="invoice_branch", status="queued",
            idempotency_key=idempotency_key,
            payload={
                "branch_id": branch_id, "original": fixture,
                "request": payload.model_dump(mode="json"),
            },
            attempt_count=0, max_attempts=3,
        )
        session.add(job)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing_job = session.scalar(select(ReplayJob).where(
                ReplayJob.idempotency_key == idempotency_key,
            ))
            if existing_job is None:
                raise HTTPException(409, detail={"code": "branch_creation_conflict"}) from exc
            return {
                "run_id": run_id, "branch_id": existing_job.payload["branch_id"],
                "job_id": existing_job.id, "status": existing_job.status,
                "mode": "branch_replay", "fork_checkpoint_id": payload.checkpoint_id,
            }
        return {
            "run_id": run_id, "branch_id": branch_id, "job_id": job.id,
            "status": job.status, "mode": "branch_replay",
            "fork_checkpoint_id": checkpoint.id,
        }


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    with SessionLocal() as session:
        job = session.get(ReplayJob, job_id)
        if job is None:
            raise HTTPException(404, detail={"code": "job_not_found"})
        source_run_id = (job.payload.get("original") or {}).get("id")
        if source_run_id:
            _require_run_scope(session, request, source_run_id)
        return {
            "id": job.id, "type": job.job_type, "status": job.status,
            "attempt_count": job.attempt_count, "max_attempts": job.max_attempts,
            "error": job.error, "result": job.result,
            "lease_expires_at": job.lease_expires_at,
        }


@router.get("/runs/{run_id}/compare")
def compare_run_branches(
    run_id: str, request: Request, left_branch_id: str, right_branch_id: str
):
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        left = _stored_run_fixture(session, run, left_branch_id)
        right = _stored_run_fixture(session, run, right_branch_id)
        left_branch = session.get(Branch, left_branch_id)
        right_branch = session.get(Branch, right_branch_id)
        if right_branch.parent_branch_id != left_branch.id:
            raise HTTPException(
                422, detail={"code": "branches_do_not_share_requested_lineage"}
            )
    comparison = compare_branches(
        left["events"], right["events"], left["final_state"], right["final_state"],
        fork_event_id=right_branch.fork_event_id,
    )
    comparison["left_final_output"] = {
        key: left["final_state"].get(key)
        for key in ("answer", "selected_invoice", "payment_status")
    }
    comparison["right_final_output"] = {
        key: right["final_state"].get(key)
        for key in ("answer", "selected_invoice", "payment_status")
    }
    comparison["left_branch_id"] = left_branch_id
    comparison["right_branch_id"] = right_branch_id
    return comparison


@router.post("/demo/regression")
def run_demo_regression():
    """Execute the bounded synthetic buggy/fixed selector gate; no database/provider calls."""
    from app.regression import run_regression

    return run_regression()


@router.post("/admin/live-sessions", status_code=status.HTTP_201_CREATED)
def create_live_session(payload: LiveSessionRequest, request: Request):
    """Issue a short-lived project-scoped live authorization to an admin."""
    if (
        settings.demo_mode
        or not settings.live_inference_enabled
        or not settings.openai_api_key
        or len(settings.live_admin_token or "") < 32
    ):
        raise HTTPException(403, detail={"code": "live_inference_disabled"})
    authorize_live_admin(request)
    with SessionLocal() as session:
        project = session.get(Project, str(payload.project_id))
        if project is None:
            raise HTTPException(404, detail={"code": "project_not_found"})
    if not rate_limiter.allow(
        f"live-session-admin:{token_digest(request.headers.get('authorization', ''))}",
        limit=5,
    ):
        raise HTTPException(429, detail={"code": "rate_limit_exceeded"})
    token, record = live_sessions.issue(str(payload.project_id))
    return {
        "session_token": token,
        "expires_in_seconds": max(0, int(record.expires_at - __import__("time").time())),
        "token_budget": record.remaining_tokens,
        "storage": "memory_only_revoked_on_restart",
    }


@router.post("/runs/{run_id}/live-continuations", status_code=status.HTTP_201_CREATED)
def live_continue(run_id: str, payload: LiveContinuationRequest, request: Request):
    """Continue only the supported invoice graph's final node using a fresh BYOK call."""
    if (
        settings.demo_mode
        or not settings.live_inference_enabled
        or not settings.openai_api_key
        or len(settings.live_admin_token or "") < 32
    ):
        raise HTTPException(403, detail={"code": "live_inference_disabled"})
    live_session = resolve_live_session(request)
    if not rate_limiter.allow(
        f"live-session:{token_digest(request.headers.get('authorization', ''))}",
        limit=settings.live_requests_per_minute,
    ):
        raise HTTPException(429, detail={"code": "live_rate_limit_exceeded"})

    from app.demo_agent import GRAPH_REVISION

    with SessionLocal() as session:
        run = session.get(Run, run_id)
        if run is None or run.project_id != live_session.project_id:
            raise HTTPException(404, detail={"code": "run_not_found"})
        branch = session.get(Branch, payload.branch_id)
        checkpoint = session.get(Checkpoint, payload.checkpoint_id)
        if (
            branch is None
            or branch.run_id != run_id
            or checkpoint is None
            or checkpoint.run_id != run_id
            or checkpoint.branch_id != branch.id
        ):
            raise HTTPException(404, detail={"code": "checkpoint_not_found"})
        if (
            checkpoint.graph_revision != GRAPH_REVISION
            or checkpoint.serializer_version != 1
            or checkpoint.pending_node != "format_answer"
        ):
            raise HTTPException(409, detail={"code": "live_checkpoint_incompatible"})
        state = checkpoint.state
        invoice = state.get("selected_invoice")
        if not isinstance(invoice, dict) or not {
            "id", "issued_at", "payment_status", "total"
        }.issubset(invoice):
            raise HTTPException(409, detail={"code": "live_checkpoint_state_invalid"})
        safe_invoice, _ = redact({
            key: invoice[key] for key in ("id", "issued_at", "payment_status", "total")
        })
        prompt = (
            "Answer the synthetic invoice question concisely using this invoice data only. "
            "Do not call tools or suggest external actions. Data: "
            + canonical_json(safe_invoice)
        )
        if not live_sessions.reserve(live_session, payload.max_tokens):
            raise HTTPException(429, detail={"code": "live_token_budget_exceeded"})
        source_trace_id = run.trace_id
        parent_branch_id = branch.id
        fork_event_id = session.scalar(select(Event.id).where(
            Event.run_id == run_id,
            Event.branch_id == branch.id,
            Event.sequence == checkpoint.event_sequence,
        ))
        checkpoint_id = checkpoint.id

    provider = OpenAICompatibleProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        timeout_seconds=settings.live_timeout_seconds,
    )
    try:
        completion = provider.complete(prompt, max_tokens=payload.max_tokens)
    except ProviderCallError:
        raise HTTPException(502, detail={"code": "live_provider_failed_or_timed_out"}) from None

    live_branch_id = f"{run_id[:55]}:live_{uuid4().hex[:18]}"
    output_payload, output_redacted = redact({
        "answer": completion["text"],
        "mode": "live_continuation",
        "nondeterministic": True,
        "provider": "openai_compatible",
        "model": settings.openai_model,
        "prompt_tokens": completion["prompt_tokens"],
        "completion_tokens": completion["completion_tokens"],
        "reserved_token_budget": payload.max_tokens,
    })
    with SessionLocal() as session:
        session.add(Branch(
            id=live_branch_id,
            run_id=run_id,
            parent_branch_id=parent_branch_id,
            fork_event_id=fork_event_id,
            fork_checkpoint_id=checkpoint_id,
            mode="live_continuation",
        ))
        session.flush()
        live_final_state, final_state_redacted = redact(
            {**state, "answer": completion["text"]}
        )
        output_event = EventEnvelope(
            run_id=run_id,
            branch_id=live_branch_id,
            sequence=1,
            trace_id=source_trace_id,
            span_id=f"{int(uuid4().hex[:16], 16) or 1:016x}",
            event_type="agent.output",
            node_name="live_answer",
            payload=output_payload,
            redaction_applied=output_redacted,
        )
        completion_event = EventEnvelope(
            run_id=run_id,
            branch_id=live_branch_id,
            sequence=2,
            trace_id=source_trace_id,
            span_id=f"{int(uuid4().hex[:16], 16) or 1:016x}",
            parent_span_id=output_event.span_id,
            event_type="run.completed",
            node_name="live_continuation",
            payload={
                "mode": "live_continuation",
                "nondeterministic": True,
                "final_state": live_final_state,
            },
            redaction_applied=final_state_redacted,
        )
        store_event(session, output_event)
        store_event(session, completion_event)
        session.commit()
    return {
        "run_id": run_id,
        "branch_id": live_branch_id,
        "parent_branch_id": parent_branch_id,
        "fork_checkpoint_id": checkpoint_id,
        "mode": "live_continuation",
        "nondeterministic": True,
        "final_output": output_payload,
        "remaining_token_budget": live_session.remaining_tokens,
    }


@router.get("/runs/{run_id}/branches/{branch_id}/fixture")
def export_branch_fixture(run_id: str, branch_id: str, request: Request):
    with SessionLocal() as session:
        run = _require_run_scope(session, request, run_id)
        branch = session.get(Branch, branch_id)
        if branch is None or branch.run_id != run_id or branch.mode != "branch_replay":
            raise HTTPException(404, detail={"code": "branch_not_found"})
        if not session.scalar(select(ReplayJob).where(
            ReplayJob.job_type == "invoice_branch",
            ReplayJob.status == "succeeded",
            ReplayJob.payload["branch_id"].as_string() == branch_id,
        )):
            raise HTTPException(409, detail={"code": "branch_not_completed"})
        source = _stored_run_fixture(session, run, branch.parent_branch_id)
        branch_fixture = _stored_run_fixture(session, run, branch_id)
        override = session.get(BranchOverride, branch_id)
    fixture = {
        "schema_version": 1, "fixture_type": "agentflight.branch_replay",
        "mode": "branch_replay", "source_run_id": run_id,
        "source_branch_id": branch.parent_branch_id, "branch_id": branch_id,
        "fork_checkpoint_id": branch.fork_checkpoint_id,
        "fork_event_id": branch.fork_event_id,
        "source_events": source["events"], "branch_events": branch_fixture["events"],
        "recordings": branch_fixture["recordings"],
        "override": {
            "target_fingerprint": override.target_fingerprint,
            "replacement": override.replacement,
            "replacement_hash": override.replacement_hash,
        },
        "expected_final_state_hash": canonical_hash(branch_fixture["final_state"]),
    }
    sanitized, changed = redact(fixture)
    return {"sanitized": True, "redaction_applied": changed, "fixture": sanitized}


@router.get("/health")
def health():
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable"},
        ) from exc
    mode = "synthetic_demo" if settings.demo_mode else "self_host"
    return {"status": "ok", "mode": mode, "database": "ready"}
