from uuid import uuid4

from agentflight import AgentFlightTracer
from agentflight.events import canonical_hash
from app.demo_agent import GRAPH_REVISION, build_invoice_graph
from app.services.replay import RecordedProvider
from app.services.replay_sandbox import validate_replay_inputs

PENDING_NODES = {
    "get_customer": "get_invoices",
    "get_invoices": "select_invoice",
    "select_invoice": "read_status",
    "read_status": "format_answer",
}
EVENT_TYPES = {
    "get_customer": "tool.result",
    "get_invoices": "tool.result",
    "select_invoice": "agent.decision",
    "read_status": "tool.result",
    "format_answer": "agent.output",
}


def execute_demo(customer_id: str, question: str) -> dict:
    run_id = f"run_{uuid4().hex[:12]}"
    branch_id = f"{run_id}:main"
    provider = RecordedProvider(mode="record", graph_revision=GRAPH_REVISION)
    capture = AgentFlightTracer().capture_graph(
        build_invoice_graph(provider),
        {"customer_id": customer_id, "question": question, "evidence": []},
        run_id=run_id,
        branch_id=branch_id,
        graph_revision=GRAPH_REVISION,
        event_types=EVENT_TYPES,
        pending_nodes=PENDING_NODES,
    )
    state = capture.final_state
    return {
        "id": capture.run_id,
        "branch_id": capture.branch_id,
        "trace_id": capture.trace_id,
        "status": capture.status,
        "events": [event.model_dump(mode="json") for event in capture.events],
        "recordings": [item.model_dump(mode="json") for item in provider.recordings],
        "final_state_hash": canonical_hash(state),
        "final_output": {
            "answer": state["answer"],
            "selected_invoice": state["selected_invoice"],
            "payment_status": state["payment_status"],
        },
    }


def execute_recorded_replay(
    *, customer_id: str, question: str, recordings: list[dict],
    initial_state: dict | None = None, checkpoint: dict | None = None,
) -> dict:
    """Re-execute the invoice graph using recorded outputs exclusively."""
    provider = RecordedProvider(
        mode="replay", graph_revision=GRAPH_REVISION, recordings=recordings,
    )
    start_node = "get_customer"
    if checkpoint is not None:
        from app.services.replay import restore_checkpoint

        restored = restore_checkpoint(
            checkpoint, graph_revision=GRAPH_REVISION, supported_nodes=set(PENDING_NODES.values()),
        )
        start_node = restored["pending_node"]
        initial_state = restored["state"]
        provider.seed_occurrences(initial_state.get("tool_calls", []))
    state = initial_state or {"customer_id": customer_id, "question": question, "evidence": []}
    validate_replay_inputs(recordings, state)
    capture = AgentFlightTracer(redact_payloads=False).capture_graph(
        build_invoice_graph(provider, start_node=start_node),
        state,
        graph_revision=GRAPH_REVISION,
        event_types=EVENT_TYPES,
        pending_nodes=PENDING_NODES,
    )
    provider.assert_complete()
    return {
        "status": "recorded_replay",
        "events": [event.model_dump(mode="json") for event in capture.events],
        "final_state": capture.final_state,
        "final_state_hash": canonical_hash(capture.final_state),
    }
