import hmac

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import router
from app.security import (
    RequestBodyLimitMiddleware,
    authorize_live_admin,
    bearer_token,
    project_for_token,
    rate_limiter,
    resolve_live_session,
)
from app.settings import settings

app = FastAPI(
    title="AgentFlight API",
    version="0.1.0",
    description="Synthetic, provider-free agent trace playground",
)
app.include_router(router)


@app.middleware("http")
async def security_response_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def security_gate(request, call_next):
    """Bound requests and authenticate every private self-host API request."""
    path = request.url.path
    if path.startswith("/api/v1") and request.method != "OPTIONS":
        try:
            declared_length = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": {"code": "invalid_content_length"}}, status_code=400)
        if declared_length < 0 or declared_length > settings.max_request_bytes:
            return JSONResponse({"detail": {"code": "request_too_large"}}, status_code=413)

        client_ip = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(
            f"api:{client_ip}", limit=settings.public_requests_per_minute
        ):
            return JSONResponse(
                {"detail": {"code": "rate_limit_exceeded"}},
                status_code=429,
                headers={"Retry-After": "60"},
            )

        if not settings.demo_mode and path != "/api/v1/health":
            if path == "/api/v1/projects" and request.method == "POST":
                configured = settings.bootstrap_token or ""
                provided = request.headers.get("x-agentflight-bootstrap-token", "")
                if len(configured) < 32 or not hmac.compare_digest(configured, provided):
                    return JSONResponse(
                        {"detail": {"code": "bootstrap_authorization_required"}},
                        status_code=403,
                    )
            elif path == "/api/v1/admin/live-sessions" and request.method == "POST":
                try:
                    authorize_live_admin(request)
                except Exception:
                    return JSONResponse(
                        {"detail": {"code": "live_admin_authorization_required"}},
                        status_code=403,
                    )
            elif path.endswith("/live-continuations") and request.method == "POST":
                if (
                    not settings.live_inference_enabled
                    or not settings.openai_api_key
                    or not settings.live_admin_token
                ):
                    return JSONResponse(
                        {"detail": {"code": "live_inference_disabled"}}, status_code=403
                    )
                try:
                    request.state.live_session = resolve_live_session(request)
                except Exception:
                    return JSONResponse(
                        {"detail": {"code": "live_session_invalid_or_expired"}},
                        status_code=401,
                    )
            elif path not in {"/api/v1/demo/runs", "/api/v1/demo/regression"}:
                try:
                    request.state.project_id = project_for_token(bearer_token(request))
                except SQLAlchemyError:
                    return JSONResponse(
                        {"detail": {"code": "authorization_unavailable"}}, status_code=503
                    )
                if not request.state.project_id:
                    return JSONResponse(
                        {"detail": {"code": "project_authorization_required"}}, status_code=401
                    )
    return await call_next(request)


app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-AgentFlight-Bootstrap-Token"],
)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
