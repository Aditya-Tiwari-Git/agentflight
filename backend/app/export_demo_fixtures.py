"""Regenerate bundled original/branch/regression fixtures from real synthetic graph runs."""

from __future__ import annotations

import json
from pathlib import Path

from agentflight.redaction import redact

from app.regression import run_regression
from app.schemas import BranchForkRequest, InvoiceOverrideItem
from app.services.branch_service import compare_branches, execute_invoice_branch

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures" / "invoice_failure"


def main() -> None:
    source = json.loads((FIXTURES / "initial-run.json").read_text(encoding="utf-8"))
    completion = next(
        event for event in reversed(source["events"])
        if event["event_type"] == "run.completed"
    )
    source["final_state"] = completion["payload"]["final_state"]
    checkpoint = next(
        event["payload"] for event in source["events"]
        if event["event_type"] == "checkpoint.saved"
        and event["payload"].get("pending_node") == "get_invoices"
    )
    replacement = [
        InvoiceOverrideItem(
            id="INV-009", issued_at="2025-03-02", payment_status="pending", total=245,
        ),
        InvoiceOverrideItem(
            id="INV-001", issued_at="2025-01-10", payment_status="paid", total=120,
        ),
    ]
    request = BranchForkRequest(checkpoint_id=checkpoint["checkpoint_id"], replacement=replacement)
    branch_id = f"{source['id']}:branch_demo_fix"
    branch = execute_invoice_branch(source, request, branch_id=branch_id)
    comparison = compare_branches(
        source["events"], branch["events"], source["final_state"], branch["final_state"],
        fork_event_id=branch["fork_event_id"],
    )
    comparison["left_final_output"] = {
        key: source["final_state"].get(key)
        for key in ("answer", "selected_invoice", "payment_status")
    }
    comparison["right_final_output"] = branch["final_output"]
    comparison["left_branch_id"] = source["branch_id"]
    comparison["right_branch_id"] = branch_id
    fixture = {
        "schema_version": 1,
        "fixture_type": "agentflight.recruiter_demo",
        "mode": "fixture_browsing",
        "source_run": source,
        "corrected_branch": branch,
        "comparison": comparison,
        "regression": run_regression(),
    }
    sanitized, _ = redact(fixture)
    (FIXTURES / "recruiter-demo.json").write_text(
        json.dumps(sanitized, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    print(json.dumps({
        "fixture": str(FIXTURES / "recruiter-demo.json"),
        "branch": branch["branch_id"],
        "selected_invoice": branch["final_output"]["selected_invoice"]["id"],
        "first_divergence": comparison["first_observable_divergence"],
        "regression_gate_passed": fixture["regression"]["regression_gate_passed"],
    }, indent=2))


if __name__ == "__main__":
    main()
