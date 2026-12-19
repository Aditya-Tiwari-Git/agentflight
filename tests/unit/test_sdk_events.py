import pytest
from agentflight.events import EventEnvelope, canonical_hash
from agentflight.redaction import redact
from agentflight.tracing import AgentFlightTracer
from app.schemas import EventBatchRequest
from app.services.event_sanitizer import sanitize_event
from pydantic import ValidationError


def test_event_payload_hash_is_canonical_and_verified():
    event = EventEnvelope(
        run_id="run_test",
        branch_id="run_test:main",
        sequence=1,
        trace_id="1" * 32,
        span_id="2" * 16,
        event_type="tool.result",
        node_name="lookup",
        payload={"z": 2, "a": 1},
    )
    assert event.payload_hash == canonical_hash({"z": 2, "a": 1})
    assert event.model_dump(mode="json")["schema_version"] == 1
    with pytest.raises(ValueError, match="payload_hash"):
        EventEnvelope.model_validate(
            event.model_dump(mode="json") | {"payload_hash": "0" * 64}
        )


def test_redaction_marks_sensitive_keys_and_email_addresses():
    value, changed = redact({"api_key": "secret", "note": "contact dev@example.com"})
    assert changed is True
    assert value == {"api_key": "[REDACTED]", "note": "contact [REDACTED]"}


def test_server_sanitizes_event_before_persistence_and_rehashes_checkpoint():
    event = EventEnvelope(
        run_id="run_test",
        branch_id="run_test:main",
        sequence=1,
        trace_id="1" * 32,
        span_id="2" * 16,
        event_type="checkpoint.saved",
        node_name="lookup",
        payload={
            "checkpoint_id": "cp_test",
            "graph_revision": "v1",
            "serializer_version": 1,
            "pending_node": "lookup",
            "state": {"customer_email": "dev@example.com", "status": "ok"},
            "state_hash": canonical_hash(
                {"customer_email": "dev@example.com", "status": "ok"}
            ),
        },
    )
    stored = sanitize_event(event)
    assert stored.payload["state"]["customer_email"] == "[REDACTED]"
    assert stored.payload["state_hash"] == canonical_hash(stored.payload["state"])
    assert stored.payload_hash == canonical_hash(stored.payload)
    assert stored.redaction_applied is True


def test_unsafe_non_json_checkpoint_values_fail_closed():
    with pytest.raises(TypeError, match="Unsupported event value type"):
        EventEnvelope(
            run_id="run_test",
            branch_id="run_test:main",
            sequence=1,
            trace_id="1" * 32,
            span_id="2" * 16,
            event_type="checkpoint.saved",
            node_name="node",
            payload={"state": {"unsafe": object()}},
        )


def test_event_batch_rejects_events_after_terminal_status():
    common = {
        "run_id": "run_test",
        "branch_id": "run_test:main",
        "trace_id": "1" * 32,
        "span_id": "2" * 16,
        "node_name": "node",
        "payload": {},
    }
    terminal = EventEnvelope(
        **common,
        sequence=1,
        event_type="run.completed",
    )
    following = EventEnvelope(
        **(common | {"sequence": 2, "span_id": "3" * 16, "event_type": "node.completed"})
    )
    with pytest.raises(ValidationError, match="terminal run event"):
        EventBatchRequest(events=[terminal, following])


def test_tracer_uses_otel_ids_and_marks_redacted_events():
    class OneNodeGraph:
        def stream(self, inputs, *, stream_mode):
            assert stream_mode == "updates"
            yield {"node": {"api_key": "private-value", "result": inputs["result"]}}

    captured = AgentFlightTracer().capture_graph(
        OneNodeGraph(),
        {"result": "ok"},
        graph_revision="unit-test",
        pending_nodes={"node": None},
    )
    node_event = next(event for event in captured.events if event.node_name == "node")
    assert len(captured.trace_id) == 32 and int(captured.trace_id, 16) > 0
    assert len(node_event.span_id) == 16 and int(node_event.span_id, 16) > 0
    assert node_event.parent_span_id == captured.events[0].span_id
    assert node_event.payload["output"]["api_key"] == "[REDACTED]"
    assert node_event.redaction_applied is True
