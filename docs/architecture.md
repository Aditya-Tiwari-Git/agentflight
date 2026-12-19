# AgentFlight architecture

## Local and self-hosted deployment

```mermaid
flowchart LR
  SDK[Python SDK / LangGraph] -->|versioned envelopes, OTel IDs| API[FastAPI API]
  Browser[Next.js static dashboard] -->|REST / JSON| API
  API -->|SQLAlchemy / JSONB| PG[(PostgreSQL)]
  Worker[Separate worker process] -->|lease durable jobs| PG
  Worker -->|fixed trusted graph + recordings| Replay[Replay and branch services]
  API --> Capture[Synthetic invoice graph]
  API -. separately authorized only in private self-host mode .-> BYOK[Fixed-host BYOK provider adapter]
```

FastAPI and worker are separate processes built from one backend Docker image. PostgreSQL stores append-only events, versioned JSON checkpoints, branches, overrides, and durable replay jobs. Redis is not required. The frontend is compatible with static export and contains no provider credentials. The public synthetic endpoint executes a fixed graph without AI keys. Public hosting may use bounded synchronous synthetic operations; self-host Compose starts a durable queue worker.

## Optional cloud demo deployment

```mermaid
flowchart LR
  User[Browser] -->|static assets| Pages[Cloudflare Pages]
  User -->|HTTPS API| Render[Render free FastAPI]
  Render -->|TLS pooled PostgreSQL| Neon[Neon Free PostgreSQL]
  Render -. live inference disabled .-> LLM[Provider]
  Render -. not available on free Render worker tier .-> Worker[Durable replay worker]
```

This topology serves the static demo and synthetic API. Render free web service sleep causes a cold start; Neon Free has bounded monthly compute/storage/egress. No always-on worker is included in Render's free tier, so queued replay/branch jobs will remain queued until a worker is separately hosted. See [deployment guide](deployment.md) and its dated official provider limits.

## Capture and event storage

The SDK observes LangGraph update streams, correlates each event with OpenTelemetry trace/span IDs, validates JSON, redacts on the client, and sends bounded versioned event envelopes. The API independently redacts ingress before persistence. Payload and checkpoint state hashes are recalculated over the stored redacted values; this protects storage but can reduce replay fidelity. Event identity and sequence constraints make ingestion idempotent and append-only.

## Replay and branching

Recorded replay calls only trusted built-in graph code and uses captured outputs with canonical request fingerprints. Missing or mismatched recordings and incompatible checkpoints fail closed. Checkpoint branches store immutable parent lineage and validated overrides; durable jobs are leased with PostgreSQL row locking. First divergence is the earliest observed normalized difference, not a root-cause claim. See [replay semantics](replay-semantics.md).

Replay is data-bounded but not an OS-isolated process/container. A multi-tenant deployment handling hostile trace input should run replay in a restricted worker container with network egress disabled and explicit CPU/memory/time limits.

## Live continuation

Private self-host deployments may separately enable a server-side OpenAI-compatible provider adapter. A distinct admin credential issues short-lived project-scoped continuation sessions with token and rate budgets. The supported path is one final-answer node on the synthetic invoice graph. It is labeled nondeterministic; tools and external writes remain blocked. Public demo mode disables live inference regardless of configured provider credentials.

## Main persistence entities

- `projects`, `agents`, `runs`, and `branches` establish project-scoped execution identity and lineage.
- `events` is append-only and unique by `(run_id, branch_id, sequence)`; schema version, OTel IDs, UTC timestamp, canonical payload hash, and redaction status are stored.
- `checkpoints` hold bounded versioned JSON with graph/serializer version, pending node, and state hash. Untrusted pickle is never accepted.
- `branch_overrides` stores validated immutable override data.
- `replay_jobs` is a durable PostgreSQL queue for the separate worker.

## Operations and verified status

Run `docker compose up --build` for a local synthetic demo. Compose uses local development database credentials and is not production hardening. Cloud provider deployment is prepared but not performed or verified. Rate limits and live sessions are process-local and require a shared service before running multiple API replicas. Check [implementation status](implementation-status.md) for commands actually run and remaining limits.
