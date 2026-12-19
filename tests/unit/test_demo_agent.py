from agentflight import AgentFlightTracer
from app.demo_agent import INVOICES, invoice_graph
from app.services.run_service import execute_demo


def test_demo_graph_reproduces_wrong_first_invoice_without_provider():
    result = invoice_graph.invoke(
        {"customer_id": "C-104", "question": "latest invoice status?", "evidence": []}
    )
    assert len(result["evidence"]) == 5
    assert result["selected_invoice"]["id"] == "INV-001"
    assert result["answer"].endswith("is paid.")
    assert INVOICES[1]["id"] == "INV-009"


def test_capture_contains_ordered_events_and_full_checkpoints():
    run = execute_demo("C-104", "latest invoice status?")
    assert len(run["events"]) == 11
    assert [event["sequence"] for event in run["events"]] == list(range(1, 12))
    checkpoint = next(
        event["payload"]
        for event in run["events"]
        if event["event_type"] == "checkpoint.saved"
        and event["node_name"] == "get_invoices"
    )
    assert checkpoint["pending_node"] == "select_invoice"
    assert checkpoint["state"]["customer_id"] == "C-104"
    assert checkpoint["state"]["question"] == "latest invoice status?"
    assert checkpoint["state_hash"]


def test_sdk_captures_real_synthetic_langgraph_with_otel_correlation():
    captured = AgentFlightTracer().capture_graph(
        invoice_graph,
        {
            "customer_id": "C-104",
            "question": "What is my latest invoice's payment status?",
            "evidence": [],
        },
        graph_revision="invoice-demo-v1",
        pending_nodes={
            "get_customer": "get_invoices",
            "get_invoices": "select_invoice",
            "select_invoice": "read_status",
            "read_status": "format_answer",
        },
    )
    assert len(captured.events) == 11
    assert captured.final_state["selected_invoice"]["id"] == "INV-001"
    assert len({event.trace_id for event in captured.events}) == 1
    assert all(len(event.span_id) == 16 for event in captured.events)
    assert sum(event.event_type == "checkpoint.saved" for event in captured.events) == 4
