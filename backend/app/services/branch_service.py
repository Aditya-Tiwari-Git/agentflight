"""Checkpoint-fork execution and normalized run comparison for the invoice graph."""

from __future__ import annotations

from typing import Any

from agentflight import AgentFlightTracer
from agentflight.events import canonical_hash, normalize_json
from app.demo_agent import GRAPH_REVISION, build_invoice_graph
from app.schemas import BranchForkRequest
from app.services.replay import MissingRecordingError, RecordedProvider, restore_checkpoint
from app.services.run_service import EVENT_TYPES, PENDING_NODES


def execute_invoice_branch(
    original: dict[str, Any], request: BranchForkRequest, *, branch_id: str,
    downstream_recordings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fork an immutable source checkpoint, apply one validated tool result, and replay.

    A fresh synthetic capture supplies downstream recordings for the corrected path.
    Original downstream responses are excluded when their fingerprints describe the
    superseded invoice ID; if no matching response exists, strict replay fails closed.
    """
    checkpoint_event = next(
        (event for event in original["events"]
         if event["event_type"] == "checkpoint.saved"
         and event["payload"].get("checkpoint_id") == request.checkpoint_id),
        None,
    )
    if checkpoint_event is None:
        raise ValueError("checkpoint_not_found")
    checkpoint = checkpoint_event["payload"]
    restored = restore_checkpoint(
        checkpoint, graph_revision=GRAPH_REVISION,
        supported_nodes=set(PENDING_NODES.values()),
    )
    if restored["pending_node"] != "get_invoices":
        raise ValueError("checkpoint_not_before_invoice_result")
    state = restored["state"]
    source_recordings = original["recordings"]
    target = next((record for record in source_recordings
                   if record["kind"] == "tool"
                   and record["operation"] == request.target_operation
                   and record["span_context"] == "get_invoices"), None)
    if target is None:
        raise MissingRecordingError("selected tool result has no source recording")

    replacement = [item.model_dump(mode="json") for item in request.replacement]
    # Produce actual downstream captures from the corrected synthetic result.
    corrected_provider = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    corrected_capture = AgentFlightTracer().capture_graph(
        build_invoice_graph(
            corrected_provider, start_node="get_invoices", invoice_fixture=replacement,
        ),
        state,
        graph_revision=GRAPH_REVISION,
        event_types=EVENT_TYPES,
        pending_nodes=PENDING_NODES,
    )
    corrected_records = downstream_recordings if downstream_recordings is not None else [
        record.model_dump(mode="json") for record in corrected_provider.recordings
        if record.operation != request.target_operation
    ]
    prior_fingerprints = {call["fingerprint"] for call in state.get("tool_calls", [])}
    branch_recordings = [
        record for record in source_recordings
        if record["fingerprint"] in prior_fingerprints
        or record["fingerprint"] == target["fingerprint"]
    ] + corrected_records
    provider = RecordedProvider(
        mode="replay", graph_revision=GRAPH_REVISION,
        recordings=branch_recordings,
        overrides={target["fingerprint"]: replacement},
    )
    provider.seed_occurrences(state.get("tool_calls", []))
    capture = AgentFlightTracer(redact_payloads=False).capture_graph(
        build_invoice_graph(provider, start_node="get_invoices"),
        state,
        run_id=original["id"],
        branch_id=branch_id,
        graph_revision=GRAPH_REVISION,
        event_types=EVENT_TYPES,
        pending_nodes=PENDING_NODES,
    )
    provider.assert_complete()
    return {
        "branch_id": branch_id,
        "parent_branch_id": original["branch_id"],
        "fork_checkpoint_id": request.checkpoint_id,
        "fork_event_id": checkpoint_event["event_id"],
        "mode": "branch_replay",
        "status": capture.status,
        "events": [event.model_dump(mode="json") for event in capture.events],
        "final_state": capture.final_state,
        "final_state_hash": canonical_hash(capture.final_state),
        "final_output": {
            "answer": capture.final_state["answer"],
            "selected_invoice": capture.final_state["selected_invoice"],
            "payment_status": capture.final_state["payment_status"],
        },
        "recordings": branch_recordings,
        "override": {
            "target_fingerprint": target["fingerprint"],
            "replacement": replacement,
            "replacement_hash": canonical_hash(replacement),
        },
        "corrected_capture_hash": canonical_hash(corrected_capture.final_state),
    }


def _diff_values(left: Any, right: Any, path: str = "$") -> list[dict[str, Any]]:
    left = normalize_json(left)
    right = normalize_json(right)
    if isinstance(left, dict) and isinstance(right, dict):
        differences = []
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                differences.append({"path": f"{path}.{key}", "left": left.get(key),
                                    "right": right.get(key)})
            else:
                differences.extend(_diff_values(left[key], right[key], f"{path}.{key}"))
        return differences
    if isinstance(left, list) and isinstance(right, list):
        differences = []
        for index in range(max(len(left), len(right))):
            if index >= len(left) or index >= len(right):
                differences.append({"path": f"{path}[{index}]",
                                    "left": left[index] if index < len(left) else None,
                                    "right": right[index] if index < len(right) else None})
            else:
                differences.extend(_diff_values(left[index], right[index], f"{path}[{index}]"))
        return differences
    return [] if left == right else [{"path": path, "left": left, "right": right}]


def compare_branches(
    original_events: list[dict[str, Any]], branch_events: list[dict[str, Any]],
    original_state: dict[str, Any], branch_state: dict[str, Any],
    *, fork_event_id: str,
) -> dict[str, Any]:
    """Find the earliest normalized node output difference and report final diffs."""
    fork_index = next(
        index for index, event in enumerate(original_events)
        if event["event_id"] == fork_event_id
    )
    left_nodes = [event for event in original_events[fork_index + 1:]
                  if event["event_type"] in {"tool.result", "agent.decision", "agent.output"}]
    right_nodes = [event for event in branch_events
                   if event["event_type"] in {"tool.result", "agent.decision", "agent.output"}]
    first = None
    for index in range(max(len(left_nodes), len(right_nodes))):
        left = left_nodes[index] if index < len(left_nodes) else None
        right = right_nodes[index] if index < len(right_nodes) else None
        if left is None or right is None:
            first = {"index": index, "node_name": (left or right)["node_name"],
                     "reason": "event_sequence_length_changed"}
            break
        delta = _diff_values(left["payload"].get("output"), right["payload"].get("output"))
        if left["node_name"] != right["node_name"] or delta:
            first = {"index": index, "node_name": right["node_name"],
                     "reason": "normalized_event_difference", "differences": delta}
            break
    return {
        "first_observable_divergence": first,
        "state_differences": _diff_values(original_state, branch_state),
        "output_differences": _diff_values(
            {
                key: original_state.get(key)
                for key in ("answer", "selected_invoice", "payment_status")
            },
            {
                key: branch_state.get(key)
                for key in ("answer", "selected_invoice", "payment_status")
            },
        ),
        "left_state_hash": canonical_hash(original_state),
        "right_state_hash": canonical_hash(branch_state),
    }
