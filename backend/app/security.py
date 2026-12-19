"""Authentication, short-lived live sessions, and process-local rate limits."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import HTTPException, Request
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Project
from app.settings import settings


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bearer_token(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    scheme, separator, token = value.partition(" ")
    return token.strip() if separator and scheme.lower() == "bearer" and token.strip() else None


def require_bootstrap(request: Request) -> None:
    configured = settings.bootstrap_token
    provided = request.headers.get("x-agentflight-bootstrap-token", "")
    if len(configured or "") < 32 or not hmac.compare_digest(configured or "", provided):
        raise HTTPException(403, detail={"code": "bootstrap_authorization_required"})


def project_for_token(token: str | None) -> str | None:
    if not token or len(token) > 512:
        return None
    digest = token_digest(token)
    with SessionLocal() as session:
        return session.scalar(select(Project.id).where(Project.api_key_hash == digest))


@dataclass
class LiveSession:
    project_id: str
    expires_at: float
    remaining_tokens: int


class LiveSessionRegistry:
    """Ephemeral, project-bound authorizations. A restart revokes every session."""

    def __init__(self) -> None:
        self._sessions: dict[str, LiveSession] = {}
        self._lock = threading.Lock()

    def issue(self, project_id: str) -> tuple[str, LiveSession]:
        token = f"af_live_{secrets.token_urlsafe(32)}"
        record = LiveSession(
            project_id=project_id,
            expires_at=time.time() + settings.live_session_ttl_seconds,
            remaining_tokens=settings.live_token_budget,
        )
        with self._lock:
            expired = [
                key for key, value in self._sessions.items() if value.expires_at <= time.time()
            ]
            for key in expired:
                self._sessions.pop(key, None)
            self._sessions[token_digest(token)] = record
        return token, record

    def resolve(self, token: str | None) -> LiveSession | None:
        if not token or len(token) > 512:
            return None
        key = token_digest(token)
        with self._lock:
            record = self._sessions.get(key)
            if record is None:
                return None
            if record.expires_at <= time.time():
                del self._sessions[key]
                return None
            return record

    def reserve(self, record: LiveSession, tokens: int) -> bool:
        with self._lock:
            if record.expires_at <= time.time() or tokens > record.remaining_tokens:
                return False
            record.remaining_tokens -= tokens
            return True


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, *, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            recent = [hit for hit in self._hits.get(key, []) if hit > cutoff]
            if len(self._hits) > 10_000:
                self._hits = {
                    existing: hits
                    for existing, hits in self._hits.items()
                    if any(hit > cutoff for hit in hits)
                }
            if len(recent) >= limit:
                self._hits[key] = recent
                return False
            recent.append(now)
            self._hits[key] = recent
            return True


live_sessions = LiveSessionRegistry()
rate_limiter = SlidingWindowLimiter()


class RequestBodyLimitMiddleware:
    """Buffer API bodies only up to the configured bound, including chunked bodies."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/v1"):
            await self.app(scope, receive, send)
            return

        buffered = deque()
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > settings.max_request_bytes:
                    body = b'{"detail":{"code":"request_too_large"}}'
                    await send({
                        "type": "http.response.start",
                        "status": 413,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())],
                    })
                    await send({"type": "http.response.body", "body": body})
                    return
                buffered.append(message)
                if not message.get("more_body", False):
                    break
            elif message["type"] == "http.disconnect":
                buffered.append(message)
                break

        async def replay_receive():
            if buffered:
                return buffered.popleft()
            return {"type": "http.request", "body": b"", "more_body": False}

        await self.app(scope, replay_receive, send)


def authorize_live_admin(request: Request) -> None:
    configured = settings.live_admin_token
    provided = bearer_token(request) or ""
    if len(configured or "") < 32 or not hmac.compare_digest(configured or "", provided):
        raise HTTPException(403, detail={"code": "live_admin_authorization_required"})


def resolve_live_session(request: Request) -> LiveSession:
    record = live_sessions.resolve(bearer_token(request))
    if record is None:
        raise HTTPException(401, detail={"code": "live_session_invalid_or_expired"})
    return record
