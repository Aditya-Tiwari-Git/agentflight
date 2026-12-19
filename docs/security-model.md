# Security model

## Deployment trust boundaries

```mermaid
flowchart TB
  subgraph PublicBrowser[Untrusted public browser]
    UI[Static Next.js UI]
  end
  subgraph PublicAPI[Public synthetic API]
    HTTP[FastAPI bounds, CORS, rate limit]
    Demo[Fixed synthetic graph]
    DBAccess[Project-scoped API/data access]
  end
  DB[(PostgreSQL)]
  BYOK[Optional fixed-host BYOK provider]
  UI -->|bounded synthetic requests only| HTTP
  HTTP --> Demo
  HTTP --> DBAccess --> DB
  HTTP -. disabled on public deployment .-> BYOK
```

## Public demo

- Enable only the built-in synthetic scenario and bounded synthetic operations. Keep `AGENTFLIGHT_DEMO_MODE=true`, live inference disabled, provider credentials unset, and no private trace upload.
- Treat browser data, API requests, event payloads, fixtures, and query parameters as untrusted. Schemas reject extra fields, body and event payloads have size bounds, and outputs render as text.
- The static host and API return anti-framing, MIME-sniffing, referrer, and browser-permission headers. API responses are marked `no-store` to avoid caching trace data.
- The UI is static; all API calls use HTTPS in a cloud deployment. `NEXT_PUBLIC_AGENTFLIGHT_API_URL` is public configuration, never a credential.
- Configure a strict CORS allowlist. CORS is browser policy, not API authentication.

## Trusted self-host mode

- Project creation uses a bootstrap bearer token; each project API key is returned once and only its digest is stored. Private records are scoped by project. Use TLS, a secret manager, and least-privilege database credentials.
- Optional live continuation needs three separate switches: self-host mode, explicit live enablement, and server-side provider key/admin token. Admin authorization issues short-lived project-bound sessions. The supported flow is limited to a final-answer model call; there is no arbitrary code, arbitrary URL, or external-write tool.
- BYOK calls use a fixed endpoint, no redirects, bounded prompt/response/token size and timeout. Provider errors are sanitized. Keep credentials out of logs, fixtures, frontend build variables, and URLs.

## Replay, event data, and privacy

- Recorded replay uses trusted built-in graph code and captured data only. Missing or mismatched recordings/checkpoints fail closed. Replay is not an OS-isolated process; deploy with process/container egress restrictions for hostile or multi-tenant threat models.
- Event ingress is redacted server-side before persistence, and checkpoint/event hashes are recalculated over stored redacted data. This reduces replay fidelity. Review whether records remain replayable after redaction.
- Events are append-only. Project-scoped API access is enforced, but this application does not provide organization roles, SSO, or public private-trace access.
- Live sessions and rate limiting are process-local. They do not coordinate across multiple API replicas, and in-memory sessions are revoked by restart. Use one API replica for the demo; use a shared limiter/session store before horizontal scaling.
- External writes are blocked/mocked. A live continuation is labeled nondeterministic and is not evidence of real-world correctness.

## Operational limitations

Cloud free tiers can sleep, cap compute/storage/egress, or lack backup guarantees. The public deployment guide pairs Render API with Neon instead of expiring Render Postgres, but the owner must set up independent exports and verify restoration. Review [SECURITY.md](../SECURITY.md) and [deployment constraints](deployment.md) before launch.
