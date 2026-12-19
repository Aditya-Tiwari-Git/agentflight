import socket
from unittest.mock import patch

import pytest
from agentflight.events import canonical_hash
from app.demo_agent import GRAPH_REVISION
from app.services.replay import (
    FingerprintMismatchError,
    IncompatibleCheckpointError,
    MissingRecordingError,
    RecordedProvider,
    ReplayRecording,
    restore_checkpoint,
)
from app.services.replay_sandbox import ReplaySandboxError, validate_replay_inputs
from app.services.run_service import execute_demo, execute_recorded_replay


def _recorded_tool_call(*, argument: str = "x", response: str = "first"):
    provider = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    provider.call_tool("lookup", {"value": argument}, span_context="node", handler=lambda: response)
    return provider.recordings[0].model_dump(mode="json")


def test_replay_real_langgraph_without_network_has_matching_final_hash():
    original = execute_demo("C-104", "latest invoice status?")
    started = next(event for event in original["events"] if event["event_type"] == "run.started")
    inputs = started["payload"]["input"]
    with patch.object(socket.socket, "connect", side_effect=RuntimeError("network disabled")), \
         patch.object(socket.socket, "connect_ex", side_effect=RuntimeError("network disabled")):
        replay = execute_recorded_replay(
            customer_id=inputs["customer_id"], question=inputs["question"],
            recordings=original["recordings"],
        )
        assert replay["final_state_hash"] == original["final_state_hash"]
        checkpoint_event = next(
            event for event in original["events"]
            if event["event_type"] == "checkpoint.saved" and event["node_name"] == "get_customer"
        )
        resumed = execute_recorded_replay(
            customer_id=inputs["customer_id"], question=inputs["question"],
            recordings=original["recordings"], checkpoint=checkpoint_event["payload"],
        )
    assert resumed["final_state_hash"] == original["final_state_hash"]
    assert replay["final_state"]["selected_invoice"]["id"] == "INV-001"


def test_replay_sandbox_rejects_oversized_artifacts_and_state():
    with pytest.raises(ReplaySandboxError, match="size_limit_exceeded"):
        validate_replay_inputs([], {"payload": "x" * 1_000_001})
    with pytest.raises(ReplaySandboxError, match="size_limit_exceeded"):
        validate_replay_inputs([{"response": "x" * 2_000_001}], None)
    with pytest.raises(ReplaySandboxError, match="recording_count_limit_exceeded"):
        validate_replay_inputs([{}] * 65, None)


def test_missing_recording_fails_closed_without_invoking_handler():
    replay = RecordedProvider(mode="replay", graph_revision=GRAPH_REVISION)
    with pytest.raises(MissingRecordingError, match="missing recording"):
        replay.call_tool("lookup", {"value": "x"}, span_context="node",
                         handler=lambda: pytest.fail("replay invoked a live handler"))


def test_changed_request_fingerprint_fails_closed():
    recording = _recorded_tool_call()
    replay = RecordedProvider(mode="replay", graph_revision=GRAPH_REVISION, recordings=[recording])
    with pytest.raises(FingerprintMismatchError, match="fingerprint mismatch"):
        replay.call_tool("lookup", {"value": "changed"}, span_context="node")


def test_checkpoint_call_ledger_must_match_recording_artifacts():
    record = _recorded_tool_call()
    ledger = {
        "kind": record["kind"], "provider": record["provider"],
        "operation": record["operation"], "span_context": record["span_context"],
        "occurrence": record["occurrence"], "fingerprint": record["fingerprint"],
        "graph_revision": record["graph_revision"], "request": record["request"],
        "response": "tampered", "response_hash": record["response_hash"],
    }
    replay = RecordedProvider(mode="replay", graph_revision=GRAPH_REVISION, recordings=[record])
    with pytest.raises(FingerprintMismatchError, match="checkpoint call metadata"):
        replay.seed_occurrences([ledger])


def test_repeated_identical_calls_use_occurrence_context_for_distinct_records():
    recorder = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    for response in ("first", "second"):
        recorder.call_tool("lookup", {"value": "same"}, span_context="node",
                           handler=lambda result=response: result)
    records = [item.model_dump(mode="json") for item in recorder.recordings]
    assert [item["occurrence"] for item in records] == [0, 1]
    assert records[0]["fingerprint"] != records[1]["fingerprint"]
    replay = RecordedProvider(mode="replay", graph_revision=GRAPH_REVISION, recordings=records)
    assert replay.call_tool("lookup", {"value": "same"}, span_context="node")[0] == "first"
    assert replay.call_tool("lookup", {"value": "same"}, span_context="node")[0] == "second"
    replay.assert_complete()


def test_model_provider_fingerprints_messages_settings_and_schema():
    recorder = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    recorder.model_response(
        "chat", messages=[{"role": "user", "content": "hello"}], settings={"temperature": 0},
        schema={"type": "object"}, span_context="reason", handler=lambda: {"text": "hi"},
    )
    record = recorder.recordings[0].model_dump(mode="json")
    replay = RecordedProvider(mode="replay", graph_revision=GRAPH_REVISION, recordings=[record])
    with pytest.raises(FingerprintMismatchError):
        replay.model_response(
            "chat", messages=[{"role": "user", "content": "hello"}], settings={"temperature": 1},
            schema={"type": "object"}, span_context="reason",
        )


def test_checkpoint_rejects_incompatible_revision_serializer_pending_node_and_corruption():
    checkpoint = {
        "graph_revision": GRAPH_REVISION, "serializer_version": 1,
        "pending_node": "get_invoices", "state": {"customer_id": "C-104"},
    }
    checkpoint["state_hash"] = canonical_hash(checkpoint["state"])
    assert restore_checkpoint(checkpoint, graph_revision=GRAPH_REVISION,
                              supported_nodes={"get_invoices"})["pending_node"] == "get_invoices"
    cases = [
        checkpoint | {"graph_revision": "new-version"},
        checkpoint | {"serializer_version": 2},
        checkpoint | {"pending_node": "arbitrary"},
        checkpoint | {"state": {"customer_id": "changed"}},
    ]
    for incompatible in cases:
        with pytest.raises(IncompatibleCheckpointError):
            restore_checkpoint(incompatible, graph_revision=GRAPH_REVISION,
                               supported_nodes={"get_invoices"})


def test_corrupt_recording_response_hash_is_rejected():
    record = _recorded_tool_call()
    record["response"] = "tampered"
    with pytest.raises(ValueError, match="response hash"):
        ReplayRecording.model_validate(record)
