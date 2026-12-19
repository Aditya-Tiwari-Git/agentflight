"""PostgreSQL-backed replay job leasing, retries, and atomic result persistence."""

from datetime import UTC, datetime, timedelta
from typing import Any

from agentflight.events import EventEnvelope
from app.db import SessionLocal
from app.models import Branch, ReplayJob
from app.schemas import BranchForkRequest
from app.services.branch_service import execute_invoice_branch
from app.services.event_store import store_event
from app.services.replay import ReplayError
from sqlalchemy import or_, select

LEASE_SECONDS = 120


def claim_next_job() -> ReplayJob | None:
    """Claim one queued or lease-expired job atomically using SKIP LOCKED."""
    now = datetime.now(UTC)
    with SessionLocal() as session:
        job = session.scalar(
            select(ReplayJob)
            .where(
                or_(
                    ReplayJob.status == "queued",
                    (ReplayJob.status == "running") & (ReplayJob.lease_expires_at < now),
                )
            )
            .order_by(ReplayJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        if job.attempt_count >= job.max_attempts:
            job.status = "failed"
            job.error = "retry limit exhausted after expired worker lease"
            job.lease_expires_at = None
            session.commit()
            return None
        job.status = "running"
        job.attempt_count += 1
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        session.commit()
        session.expunge(job)
        return job


def _store_branch_result(
    job_id: str, result: dict[str, Any], *, expected_attempt: int,
) -> None:
    with SessionLocal() as session:
        job = session.scalar(select(ReplayJob).where(ReplayJob.id == job_id).with_for_update())
        if (
            job is None or job.status != "running"
            or job.attempt_count != expected_attempt
        ):
            raise RuntimeError("claimed replay job is no longer running")
        branch = session.get(Branch, result["branch_id"])
        if branch is None:
            raise RuntimeError("branch metadata disappeared while job was running")
        for raw in result["events"]:
            store_event(session, EventEnvelope.model_validate(raw))
        job.status = "succeeded"
        job.result = {
            "branch_id": result["branch_id"], "mode": result["mode"],
            "final_output": result["final_output"],
            "final_state_hash": result["final_state_hash"],
            "event_count": len(result["events"]),
        }
        job.error = None
        job.lease_expires_at = None
        session.commit()


def _record_failure(job_id: str, error: Exception, *, expected_attempt: int) -> None:
    with SessionLocal() as session:
        job = session.scalar(select(ReplayJob).where(ReplayJob.id == job_id).with_for_update())
        if (
            job is None or job.status != "running"
            or job.attempt_count != expected_attempt
        ):
            return
        job.error = f"{type(error).__name__}: {str(error)[:1000]}"
        job.lease_expires_at = None
        deterministic = isinstance(error, ReplayError | ValueError)
        job.status = (
            "queued" if not deterministic and job.attempt_count < job.max_attempts else "failed"
        )
        session.commit()


def process_one_job() -> bool:
    """Process one durable job. Returns false when the queue is empty."""
    job = claim_next_job()
    if job is None:
        return False
    try:
        if job.job_type != "invoice_branch":
            raise ValueError(f"unsupported replay job type: {job.job_type}")
        request = BranchForkRequest.model_validate(job.payload["request"])
        result = execute_invoice_branch(
            job.payload["original"], request, branch_id=job.payload["branch_id"],
        )
        _store_branch_result(job.id, result, expected_attempt=job.attempt_count)
    except Exception as exc:
        _record_failure(job.id, exc, expected_attempt=job.attempt_count)
    return True
