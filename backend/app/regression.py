"""Run the wrong-selector regression against buggy and corrected real LangGraphs."""

import json

from agentflight import AgentFlightTracer
from agentflight.events import canonical_hash

from app.demo_agent import FIXED_GRAPH_REVISION, GRAPH_REVISION, build_invoice_graph
from app.services.replay import RecordedProvider
from app.services.run_service import EVENT_TYPES, PENDING_NODES


def run_regression() -> dict:
    inputs = {"customer_id": "C-104", "question": "latest invoice?", "evidence": []}
    results = {}
    for name, revision, selector in (
        ("buggy", GRAPH_REVISION, "first"),
        ("fixed", FIXED_GRAPH_REVISION, "latest"),
    ):
        provider = RecordedProvider(mode="record", graph_revision=revision)
        capture = AgentFlightTracer().capture_graph(
            build_invoice_graph(provider, selector=selector), inputs,
            graph_revision=revision, event_types=EVENT_TYPES, pending_nodes=PENDING_NODES,
        )
        selected = capture.final_state["selected_invoice"]["id"]
        results[name] = {
            "selected_invoice": selected,
            "expected_latest_invoice": "INV-009",
            "assertion_passed": selected == "INV-009",
            "final_state_hash": canonical_hash(capture.final_state),
        }
    results["regression_gate_passed"] = (
        results["buggy"]["assertion_passed"] is False
        and results["fixed"]["assertion_passed"] is True
    )
    return results


def main() -> None:
    print(json.dumps(run_regression(), indent=2))


if __name__ == "__main__":
    main()
