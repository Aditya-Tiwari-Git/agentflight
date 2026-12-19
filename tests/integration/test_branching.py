import socket
from unittest.mock import patch

import pytest
from agentflight import AgentFlightTracer
from agentflight.events import canonical_hash
from app.demo_agent import (
    FIXED_GRAPH_REVISION,
    GRAPH_REVISION,
    INVOICES,
    build_invoice_graph,
)
from app.schemas import BranchForkRequest
from app.services.branch_service import compare_branches, execute_invoice_branch
from app.services.replay import FingerprintMismatchError, RecordedProvider
from app.services.run_service import EVENT_TYPES, PENDING_NODES, execute_demo
from pydantic import ValidationError


def _source_and_request():
    original = execute_demo("C-104", "What is my latest invoice's payment status?")
    checkpoint = next(
        item["payload"]["checkpoint_id"] for item in original["events"]
        if item["event_type"] == "checkpoint.saved"
        and item["payload"]["pending_node"] == "get_invoices"
    )
    request = BranchForkRequest(
        checkpoint_id=checkpoint,
        replacement=list(reversed(INVOICES)),
    )
    return original, request


def test_validated_checkpoint_fork_reorders_invoices_and_compares_first_divergence():
    original, request = _source_and_request()
    with patch.object(socket.socket, "connect", side_effect=RuntimeError("network disabled")), \
         patch.object(socket.socket, "connect_ex", side_effect=RuntimeError("network disabled")):
        branch = execute_invoice_branch(original, request, branch_id="run_demo:branch_fix")
    assert branch["mode"] == "branch_replay"
    assert branch["final_output"]["selected_invoice"]["id"] == "INV-009"
    assert branch["final_output"]["payment_status"] == "pending"
    assert branch["final_output"]["answer"].endswith("is pending.")
    assert original["final_output"]["selected_invoice"]["id"] == "INV-001"
    comparison = compare_branches(
        original["events"], branch["events"],
        next(event["payload"]["final_state"] for event in original["events"]
             if event["event_type"] == "run.completed"),
        branch["final_state"], fork_event_id=branch["fork_event_id"],
    )
    assert comparison["first_observable_divergence"]["node_name"] == "get_invoices"
    assert comparison["state_differences"]
    assert comparison["output_differences"]
    assert comparison["left_state_hash"] != comparison["right_state_hash"]
    assert branch["final_state_hash"] == canonical_hash(branch["final_state"])


def test_branch_mismatched_downstream_recording_fails_closed():
    original, request = _source_and_request()
    stale_status = [record for record in original["recordings"]
                    if record["operation"] == "invoice.status"]
    with pytest.raises(FingerprintMismatchError, match="fingerprint mismatch"):
        execute_invoice_branch(
            original, request, branch_id="run_demo:branch_mismatch",
            downstream_recordings=stale_status,
        )


def test_override_schema_rejects_unknown_fields_and_duplicate_invoices():
    original, request = _source_and_request()
    values = request.model_dump(mode="json")
    values["replacement"][0]["external_url"] = "https://example.invalid"
    with pytest.raises(ValidationError):
        BranchForkRequest.model_validate(values)
    values = request.model_dump(mode="json")
    values["replacement"] = [INVOICES[0], INVOICES[0]]
    with pytest.raises(ValidationError, match="unique"):
        BranchForkRequest.model_validate(values)
    assert original["final_output"]["selected_invoice"]["id"] == "INV-001"


def test_buggy_selector_fails_regression_and_fixed_selector_passes():
    input_state = {"customer_id": "C-104", "question": "latest invoice?", "evidence": []}
    buggy_provider = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    buggy = AgentFlightTracer().capture_graph(
        build_invoice_graph(buggy_provider, selector="first"), input_state,
        graph_revision=GRAPH_REVISION, event_types=EVENT_TYPES, pending_nodes=PENDING_NODES,
    )
    assert buggy.final_state["selected_invoice"]["id"] == "INV-001"
    buggy_assertion_passed = buggy.final_state["selected_invoice"]["id"] == "INV-009"
    assert buggy_assertion_passed is False

    fixed_provider = RecordedProvider(mode="record", graph_revision=FIXED_GRAPH_REVISION)
    fixed = AgentFlightTracer().capture_graph(
        build_invoice_graph(fixed_provider, selector="latest"), input_state,
        graph_revision=FIXED_GRAPH_REVISION, event_types=EVENT_TYPES, pending_nodes=PENDING_NODES,
    )
    fixed_assertion_passed = fixed.final_state["selected_invoice"]["id"] == "INV-009"
    assert fixed_assertion_passed is True
    assert fixed.final_state["payment_status"] == "pending"
