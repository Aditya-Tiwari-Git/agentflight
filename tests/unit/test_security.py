import json
import time

import httpx
import pytest
from agentflight.redaction import redact
from app.main import app
from app.schemas import LiveContinuationRequest, RecordedReplayRequest
from app.security import LiveSessionRegistry, SlidingWindowLimiter
from app.services.byok_provider import (
    OPENAI_CHAT_COMPLETIONS_URL,
    OpenAICompatibleProvider,
    ProviderCallError,
)
from app.settings import settings
from fastapi.testclient import TestClient
from pydantic import ValidationError

client = TestClient(app)


def test_api_responses_set_security_and_no_store_headers():
    response = client.get("/api/v1/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )
    assert response.headers["cache-control"] == "no-store"


def test_public_instance_disables_live_endpoints_even_when_key_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "live_inference_enabled", True)
    monkeypatch.setattr(settings, "live_admin_token", "owner-secret")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-owner-key")
    response = client.post(
        "/api/v1/admin/live-sessions",
        headers={"Authorization": "Bearer owner-secret"},
        json={"project_id": "00000000-0000-4000-8000-000000000001"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "live_inference_disabled"

    continuation = client.post(
        "/api/v1/runs/run_public/live-continuations",
        json={"branch_id": "run_public:main", "checkpoint_id": "cp", "max_tokens": 1},
    )
    assert continuation.status_code == 403
    assert continuation.json()["detail"]["code"] == "live_inference_disabled"


def test_replay_contract_rejects_arbitrary_code_payload():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        RecordedReplayRequest.model_validate(
            {"branch_id": "safe", "python_code": "__import__('os').system('whoami')"}
        )
    arbitrary_route = client.post("/api/v1/execute", json={"code": "print(1)"})
    assert arbitrary_route.status_code == 404
    with pytest.raises(ValidationError, match="extra_forbidden"):
        LiveContinuationRequest.model_validate(
            {
                "branch_id": "run:main",
                "checkpoint_id": "cp",
                "external_write_url": "https://example.invalid/write",
            }
        )


def test_private_api_requires_project_credentials_and_bootstrap_secret(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "bootstrap_token", "configured-bootstrap-secret")
    unauthenticated = client.get("/api/v1/runs")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["detail"]["code"] == "project_authorization_required"

    no_bootstrap = client.post("/api/v1/projects", json={"name": "private"})
    assert no_bootstrap.status_code == 403
    assert no_bootstrap.json()["detail"]["code"] == "bootstrap_authorization_required"
    short_bootstrap = client.post(
        "/api/v1/projects",
        json={"name": "private"},
        headers={"X-AgentFlight-Bootstrap-Token": settings.bootstrap_token},
    )
    assert short_bootstrap.status_code == 403


def test_private_live_continuation_requires_separately_issued_session(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "live_inference_enabled", True)
    monkeypatch.setattr(settings, "live_admin_token", "a" * 40)
    monkeypatch.setattr(settings, "openai_api_key", "server-side-key")
    response = client.post(
        "/api/v1/runs/private/live-continuations",
        json={"branch_id": "private:main", "checkpoint_id": "cp", "max_tokens": 1},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "live_session_invalid_or_expired"
    monkeypatch.setattr(settings, "live_admin_token", "too-short")
    short_admin = client.post(
        "/api/v1/admin/live-sessions",
        json={"project_id": "00000000-0000-4000-8000-000000000001"},
        headers={"Authorization": "Bearer too-short"},
    )
    assert short_admin.status_code == 403


def test_project_scoped_live_session_budget_expiry_and_isolation(monkeypatch):
    monkeypatch.setattr(settings, "live_session_ttl_seconds", 60)
    monkeypatch.setattr(settings, "live_token_budget", 300)
    registry = LiveSessionRegistry()
    token_a, session_a = registry.issue("project-a")
    token_b, session_b = registry.issue("project-b")
    assert registry.resolve(token_a).project_id == "project-a"
    assert registry.resolve(token_b).project_id == "project-b"
    assert registry.reserve(session_a, 200)
    assert not registry.reserve(session_a, 101)
    assert session_a.remaining_tokens == 100
    assert session_b.remaining_tokens == 300
    session_a.expires_at = time.time() - 1
    assert registry.resolve(token_a) is None


def test_sliding_window_rate_limit_rejects_over_limit():
    limiter = SlidingWindowLimiter()
    assert limiter.allow("session-a", limit=2)
    assert limiter.allow("session-a", limit=2)
    assert not limiter.allow("session-a", limit=2)
    assert limiter.allow("session-b", limit=2)


def test_request_size_limit_rejects_oversized_content_length(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "max_request_bytes", 1024)
    response = client.post(
        "/api/v1/demo/regression",
        content=b" " * 2048,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "request_too_large"


def test_public_rate_limit_returns_retry_after(monkeypatch):
    import app.main as main

    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "public_requests_per_minute", 1)
    monkeypatch.setattr(main, "rate_limiter", SlidingWindowLimiter())
    assert client.get("/api/v1/not-a-route").status_code == 404
    limited = client.get("/api/v1/not-a-route")
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"


def test_byok_adapter_has_fixed_host_bounded_output_and_no_redirects():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert str(request.url) == OPENAI_CHAT_COMPLETIONS_URL
        assert request.headers["authorization"] == "Bearer sk-server-secret"
        body = json.loads(request.content)
        assert body["max_tokens"] == 12
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Invoice status is pending."}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 6},
            },
        )

    provider = OpenAICompatibleProvider(
        api_key="sk-server-secret",
        model="gpt-4o-mini",
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    result = provider.complete("bounded synthetic prompt", max_tokens=12)
    assert result == {
        "text": "Invoice status is pending.",
        "prompt_tokens": 20,
        "completion_tokens": 6,
    }
    assert len(calls) == 1

    redirect_provider = OpenAICompatibleProvider(
        api_key="sk-server-secret",
        model="gpt-4o-mini",
        timeout_seconds=2,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(302, headers={"Location": "https://attacker.invalid"})
        ),
    )
    with pytest.raises(ProviderCallError) as error:
        redirect_provider.complete("prompt", max_tokens=12)
    assert "sk-server-secret" not in str(error.value)


def test_byok_adapter_timeout_is_sanitized_and_budgets_are_bounded():
    def timeout(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("contains no safe details")

    provider = OpenAICompatibleProvider(
        api_key="private-provider-secret",
        model="gpt-4o-mini",
        timeout_seconds=1,
        transport=httpx.MockTransport(timeout),
    )
    with pytest.raises(ProviderCallError, match="failed or timed out") as error:
        provider.complete("prompt", max_tokens=10)
    assert "private-provider-secret" not in str(error.value)
    with pytest.raises(ValueError, match="bounds"):
        provider.complete("prompt", max_tokens=0)
    with pytest.raises(ValueError, match="bounds"):
        provider.complete("x" * 12_001, max_tokens=10)

    oversized_provider = OpenAICompatibleProvider(
        api_key="server-key",
        model="gpt-4o-mini",
        timeout_seconds=1,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"x" * 65_000)
        ),
    )
    with pytest.raises(ProviderCallError, match="size limit"):
        oversized_provider.complete("prompt", max_tokens=10)


def test_secret_and_pii_redaction_covers_provider_and_repository_tokens():
    data = {
        "provider_api_key": "sk-proj-example-secret",
        "note": "ghp_abcdefghijklmnopqrstuvwxyz012345 and user@example.com",
    }
    redacted, changed = redact(data)
    assert changed
    assert "sk-proj-example-secret" not in json.dumps(redacted)
    assert "ghp_abcdefghijklmnopqrstuvwxyz012345" not in json.dumps(redacted)
    assert "user@example.com" not in json.dumps(redacted)
