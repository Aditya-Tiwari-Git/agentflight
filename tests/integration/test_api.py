import pytest
from agentflight import AgentFlightClient, canonical_hash
from app.db import SessionLocal
from app.demo_agent import GRAPH_REVISION, invoice_graph
from app.main import app
from app.models import Checkpoint, Event, Project
from app.services.job_queue import process_one_job
from app.services.run_service import execute_demo
from app.settings import settings
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

client = TestClient(app)


def test_demo_run_and_persisted_timeline():
    created = client.post("/api/v1/demo/runs", json={"customer_id": "C-104"})
    assert created.status_code == 201
    run = created.json()
    timeline = client.get(f"/api/v1/runs/{run['id']}/timeline").json()
    assert len(timeline["events"]) == 11
    assert [event["sequence"] for event in timeline["events"]] == list(range(1, 12))
    assert sum(event["event_type"] == "checkpoint.saved" for event in timeline["events"]) == 4
    assert run["final_output"]["selected_invoice"]["id"] == "INV-001"
    assert timeline["events"][0]["trace_id"] == run["trace_id"]
    checkpoints = client.get(f"/api/v1/runs/{run['id']}/checkpoints").json()
    assert checkpoints["total"] == 4
    with SessionLocal() as session, pytest.raises(DBAPIError):
        session.execute(
            text("UPDATE events SET event_type = 'mutated' WHERE id = :event_id"),
            {"event_id": timeline["events"][0]["event_id"]},
        )


def test_demo_rejects_non_synthetic_customer():
    response = client.post("/api/v1/demo/runs", json={"customer_id": "real-customer"})
    assert response.status_code == 422


def test_missing_run_is_structured_404():
    response = client.get("/api/v1/runs/not-a-run/timeline")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "run_not_found"


def test_sdk_capture_ingestion_is_correlated_idempotent_and_persisted(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "bootstrap_token", "integration-bootstrap-secret-long-enough")
    project = client.post(
        "/api/v1/projects",
        json={"name": "SDK integration"},
        headers={"X-AgentFlight-Bootstrap-Token": settings.bootstrap_token},
    ).json()
    auth = {"Authorization": f"Bearer {project['api_key']}"}
    agent = client.post(
        "/api/v1/agents",
        json={"project_id": project["id"], "name": "Invoice Graph"},
        headers=auth,
    ).json()

    with AgentFlightClient(
        "http://testserver", api_key=project["api_key"], http_client=client
    ) as sdk:
        capture = sdk.capture_and_upload(
            invoice_graph,
            {
                "customer_id": "C-104",
                "question": "What is my latest invoice's payment status?",
                "evidence": [],
            },
            project_id=project["id"],
            agent_id=agent["id"],
            graph_revision=GRAPH_REVISION,
            event_types={
                "get_customer": "tool.result",
                "get_invoices": "tool.result",
                "select_invoice": "agent.decision",
                "read_status": "tool.result",
                "format_answer": "agent.output",
            },
            pending_nodes={
                "get_customer": "get_invoices",
                "get_invoices": "select_invoice",
                "select_invoice": "read_status",
                "read_status": "format_answer",
            },
        )
        retry = sdk.ingest_events(capture.run_id, capture.events)
        page = sdk.get_timeline(capture.run_id, limit=5)
        checkpoint_page = sdk.get_checkpoints(capture.run_id)

    changed = capture.events[0].model_dump(mode="json")
    changed["payload"] = changed["payload"] | {"tampered": True}
    changed["payload_hash"] = canonical_hash(changed["payload"])
    conflict = client.post(
        f"/api/v1/runs/{capture.run_id}/events",
        json={"events": [changed]},
        headers=auth,
    )

    assert capture.final_state["selected_invoice"]["id"] == "INV-001"
    assert len(capture.events) == 11
    assert all(event.trace_id == capture.trace_id for event in capture.events)
    assert len({event.span_id for event in capture.events}) < len(capture.events)
    assert retry[0]["accepted"] == 0
    assert retry[0]["duplicates"] == len(capture.events)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "event_identity_conflict"
    assert len(page["events"]) == 5 and page["next_offset"] == 5
    assert checkpoint_page["total"] == 4
    with SessionLocal() as session:
        stored = session.query(Event).filter(Event.run_id == capture.run_id).count()
        stored_checkpoints = session.query(Checkpoint).filter(
            Checkpoint.run_id == capture.run_id
        ).count()
        assert stored == len(capture.events)
        assert stored_checkpoints == 4
        stored_project = session.get(Project, project["id"])
        assert stored_project.api_key_hash != project["api_key"]
        assert stored_project.api_key_hash is not None


def test_project_credentials_isolate_private_run_reads(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "bootstrap_token", "scope-bootstrap-secret-long-enough-token")
    projects = []
    for suffix in ("a", "b"):
        project = client.post(
            "/api/v1/projects",
            json={"name": f"scope {suffix}"},
            headers={"X-AgentFlight-Bootstrap-Token": settings.bootstrap_token},
        ).json()
        auth = {"Authorization": f"Bearer {project['api_key']}"}
        agent = client.post(
            "/api/v1/agents",
            json={"project_id": project["id"], "name": f"agent {suffix}"},
            headers=auth,
        ).json()
        run_id = f"scope-{suffix}"
        created = client.post(
            "/api/v1/runs",
            json={
                "id": run_id,
                "project_id": project["id"],
                "agent_id": agent["id"],
                "trace_id": ("1" if suffix == "a" else "2") * 32,
            },
            headers=auth,
        )
        assert created.status_code == 201
        projects.append((project, run_id))

    project_a, run_a = projects[0]
    auth_a = {"Authorization": f"Bearer {project_a['api_key']}"}
    visible = client.get("/api/v1/runs", headers=auth_a).json()
    visible_ids = {item["id"] for item in visible["items"]}
    assert run_a in visible_ids
    assert projects[1][1] not in visible_ids
    assert client.get(f"/api/v1/runs/{projects[1][1]}", headers=auth_a).status_code == 404


def test_live_continuation_is_authorized_project_scoped_and_redacted(monkeypatch):
    from app.api import routes
    from app.security import live_sessions

    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "bootstrap_token", "live-bootstrap-secret-long-enough-32")
    monkeypatch.setattr(settings, "live_inference_enabled", True)
    monkeypatch.setattr(settings, "live_admin_token", "live-admin-secret-long-enough-32chars")
    monkeypatch.setattr(settings, "openai_api_key", "server-side-live-provider-secret")
    monkeypatch.setattr(settings, "live_token_budget", 100)
    source_capture = execute_demo("C-104", "latest invoice status?")
    project = client.post(
        "/api/v1/projects",
        json={"name": "authorized live test"},
        headers={"X-AgentFlight-Bootstrap-Token": settings.bootstrap_token},
    ).json()
    project_auth = {"Authorization": f"Bearer {project['api_key']}"}
    agent = client.post(
        "/api/v1/agents",
        json={"project_id": project["id"], "name": "live test agent"},
        headers=project_auth,
    ).json()
    registered = client.post(
        "/api/v1/runs",
        json={
            "id": source_capture["id"],
            "project_id": project["id"],
            "agent_id": agent["id"],
            "trace_id": source_capture["trace_id"],
            "branch_id": source_capture["branch_id"],
        },
        headers=project_auth,
    )
    assert registered.status_code == 201
    uploaded = client.post(
        f"/api/v1/runs/{source_capture['id']}/events",
        json={"events": source_capture["events"]},
        headers=project_auth,
    )
    assert uploaded.status_code == 202

    checkpoint = next(
        event["payload"]
        for event in source_capture["events"]
        if event["event_type"] == "checkpoint.saved"
        and event["payload"]["pending_node"] == "format_answer"
    )

    class FixtureProvider:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == settings.openai_api_key

        def complete(self, prompt, *, max_tokens):
            assert "INV-001" in prompt
            assert max_tokens == 16
            return {
                "text": "Invoice result for person@example.com with sk-test-supersecretcredential",
                "prompt_tokens": 19,
                "completion_tokens": 13,
            }

    monkeypatch.setattr(routes, "OpenAICompatibleProvider", FixtureProvider)
    admin_auth = {"Authorization": f"Bearer {settings.live_admin_token}"}
    issued = client.post(
        "/api/v1/admin/live-sessions",
        json={"project_id": project["id"]},
        headers=admin_auth,
    )
    assert issued.status_code == 201
    live_auth = {"Authorization": f"Bearer {issued.json()['session_token']}"}
    denied_project = client.post(
        f"/api/v1/runs/{source_capture['id']}/live-continuations",
        json={
            "branch_id": source_capture["branch_id"],
            "checkpoint_id": checkpoint["checkpoint_id"],
            "max_tokens": 16,
        },
        headers={"Authorization": f"Bearer {live_sessions.issue('another-project')[0]}"},
    )
    assert denied_project.status_code == 404

    continued = client.post(
        f"/api/v1/runs/{source_capture['id']}/live-continuations",
        json={
            "branch_id": source_capture["branch_id"],
            "checkpoint_id": checkpoint["checkpoint_id"],
            "max_tokens": 16,
        },
        headers=live_auth,
    )
    assert continued.status_code == 201
    result = continued.json()
    assert result["mode"] == "live_continuation"
    assert result["nondeterministic"] is True
    assert result["remaining_token_budget"] == 84
    assert "person@example.com" not in str(result)
    assert "sk-test-supersecretcredential" not in str(result)
    timeline = client.get(
        f"/api/v1/runs/{source_capture['id']}/timeline",
        params={"branch_id": result["branch_id"]},
        headers=project_auth,
    )
    assert timeline.status_code == 200
    assert [event["event_type"] for event in timeline.json()["events"]] == [
        "agent.output",
        "run.completed",
    ]


def test_public_demo_mode_rejects_generic_sdk_ingestion():
    response = client.post("/api/v1/projects", json={"name": "not allowed in demo"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "sdk_ingestion_disabled_in_demo_mode"


def test_postgres_branch_job_persists_fork_comparison_and_sanitized_export():
    source = client.post("/api/v1/demo/runs", json={"customer_id": "C-104"}).json()
    checkpoints = client.get(f"/api/v1/runs/{source['id']}/checkpoints").json()["items"]
    fork_checkpoint = next(item for item in checkpoints if item["pending_node"] == "get_invoices")
    branch_response = client.post(
        f"/api/v1/runs/{source['id']}/branches",
        json={
            "checkpoint_id": fork_checkpoint["checkpoint_id"],
            "replacement": [
                {
                    "id": "INV-009", "issued_at": "2025-03-02",
                    "payment_status": "pending", "total": 245,
                },
                {
                    "id": "INV-001", "issued_at": "2025-01-10",
                    "payment_status": "paid", "total": 120,
                },
            ],
        },
    )
    assert branch_response.status_code == 202
    job = branch_response.json()
    duplicate = client.post(
        f"/api/v1/runs/{source['id']}/branches",
        json={
            "checkpoint_id": fork_checkpoint["checkpoint_id"],
            "replacement": [
                {
                    "id": "INV-009", "issued_at": "2025-03-02",
                    "payment_status": "pending", "total": 245,
                },
                {
                    "id": "INV-001", "issued_at": "2025-01-10",
                    "payment_status": "paid", "total": 120,
                },
            ],
        },
    ).json()
    assert duplicate["job_id"] == job["job_id"]
    assert duplicate["branch_id"] == job["branch_id"]
    assert process_one_job() is True
    completed = client.get(f"/api/v1/jobs/{job['job_id']}").json()
    assert completed["status"] == "succeeded"
    assert completed["result"]["final_output"]["selected_invoice"]["id"] == "INV-009"
    source_after = client.get(f"/api/v1/runs/{source['id']}").json()
    assert source_after["final_output"]["selected_invoice"]["id"] == "INV-001"
    branch_timeline = client.get(
        f"/api/v1/runs/{source['id']}/timeline?branch_id={job['branch_id']}"
    ).json()
    assert branch_timeline["total"] > 0
    comparison = client.get(
        f"/api/v1/runs/{source['id']}/compare",
        params={"left_branch_id": source["branch_id"], "right_branch_id": job["branch_id"]},
    ).json()
    assert comparison["first_observable_divergence"]["node_name"] == "get_invoices"
    export = client.get(
        f"/api/v1/runs/{source['id']}/branches/{job['branch_id']}/fixture"
    ).json()
    assert export["sanitized"] is True
    assert export["fixture"]["fixture_type"] == "agentflight.branch_replay"
