"""Apply the server's redaction policy before event data reaches storage."""

from agentflight.events import EventEnvelope, canonical_hash
from agentflight.redaction import redact


def sanitize_event(envelope: EventEnvelope) -> EventEnvelope:
    """Redact sensitive payload values and recalculate derived state hashes."""
    payload, changed = redact(envelope.payload)
    if envelope.event_type == "checkpoint.saved" and isinstance(payload.get("state"), dict):
        payload["state_hash"] = canonical_hash(payload["state"])
    return EventEnvelope.model_validate({
        **envelope.model_dump(mode="json"),
        "payload": payload,
        "redaction_applied": envelope.redaction_applied or changed,
        "payload_hash": "",
    })
