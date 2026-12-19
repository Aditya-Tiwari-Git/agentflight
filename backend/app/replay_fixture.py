"""Execute a recorded fixture offline and verify its normalized final state hash."""

import json
import socket
from pathlib import Path
from unittest.mock import patch

from app.services.run_service import execute_recorded_replay


def replay_fixture(path: Path) -> dict:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    started = next(event for event in fixture["events"] if event["event_type"] == "run.started")
    inputs = started["payload"]["input"]
    # Block outbound sockets during the demonstration, independent of provider design.
    with patch.object(socket.socket, "connect", side_effect=RuntimeError("network disabled")), \
         patch.object(socket.socket, "connect_ex", side_effect=RuntimeError("network disabled")):
        result = execute_recorded_replay(
            customer_id=inputs["customer_id"], question=inputs["question"],
            recordings=fixture["recordings"],
        )
    return {
        "mode": result["status"],
        "expected_state_hash": fixture["final_state_hash"],
        "actual_state_hash": result["final_state_hash"],
        "matches": result["final_state_hash"] == fixture["final_state_hash"],
        "answer": result["final_state"]["answer"],
        "outbound_socket_connections": "blocked during replay",
    }


def main() -> None:
    fixture = (
        Path(__file__).resolve().parents[2]
        / "fixtures"
        / "invoice_failure"
        / "initial-run.json"
    )
    print(json.dumps(replay_fixture(fixture), indent=2))


if __name__ == "__main__":
    main()
