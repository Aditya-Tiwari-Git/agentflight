"""Append-only persistence for validated event envelopes and checkpoint rows."""

from agentflight.events import EventEnvelope, canonical_hash
from app.models import Branch, Checkpoint, Event, Run
from app.schemas import CheckpointPayload
from fastapi import HTTPException
from sqlalchemy.orm import Session


def store_event(session: Session, envelope: EventEnvelope) -> None:
    session.add(Event(
        id=envelope.event_id,
        run_id=envelope.run_id,
        branch_id=envelope.branch_id,
        sequence=envelope.sequence,
        event_type=envelope.event_type,
        node_name=envelope.node_name,
        trace_id=envelope.trace_id,
        span_id=envelope.span_id,
        parent_span_id=envelope.parent_span_id,
        payload=envelope.payload,
        payload_hash=envelope.payload_hash,
        redaction_applied=envelope.redaction_applied,
        schema_version=envelope.schema_version,
        occurred_at=envelope.timestamp,
    ))
    if envelope.event_type == "checkpoint.saved":
        checkpoint = CheckpointPayload.model_validate(envelope.payload)
        if canonical_hash(checkpoint.state) != checkpoint.state_hash:
            raise HTTPException(422, detail={"code": "checkpoint_state_hash_mismatch"})
        session.add(Checkpoint(
            id=checkpoint.checkpoint_id,
            run_id=envelope.run_id,
            branch_id=envelope.branch_id,
            event_sequence=envelope.sequence,
            graph_revision=checkpoint.graph_revision,
            serializer_version=checkpoint.serializer_version,
            pending_node=checkpoint.pending_node,
            state=checkpoint.state,
            state_hash=checkpoint.state_hash,
        ))
    elif envelope.event_type == "run.completed":
        branch = session.get(Branch, envelope.branch_id)
        run = session.get(Run, envelope.run_id)
        if run is not None and branch is not None and branch.parent_branch_id is None:
            run.status = "completed"
            run.final_output = envelope.payload.get("final_state", envelope.payload)
    elif envelope.event_type == "run.failed":
        branch = session.get(Branch, envelope.branch_id)
        run = session.get(Run, envelope.run_id)
        if run is not None and branch is not None and branch.parent_branch_id is None:
            run.status = "failed"
