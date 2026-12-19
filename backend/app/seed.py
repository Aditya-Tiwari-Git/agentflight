"""Generate a sanitized synthetic run fixture for docs and later offline browsing."""
import json
from pathlib import Path

from app.services.run_service import execute_demo


def main() -> None:
    fixture = execute_demo("C-104", "What is my latest invoice's payment status?")
    destination = (
        Path(__file__).resolve().parents[2]
        / "fixtures"
        / "invoice_failure"
        / "initial-run.json"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    fixture_json = json.dumps(fixture, indent=2, ensure_ascii=False) + "\n"
    destination.write_text(fixture_json, encoding="utf-8")
    print("Wrote synthetic fixture to", destination.resolve())


if __name__ == "__main__":
    main()
