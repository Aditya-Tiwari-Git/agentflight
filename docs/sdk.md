# Python SDK and API onboarding

Install the local editable package from a repository checkout with `uv sync --project backend --locked`, or install the published package if/when a package release exists. Python 3.12+ is required. This repository currently documents the SDK source and does not claim a published PyPI release.

The SDK captures a LangGraph stream locally, creates OpenTelemetry-correlated version 1 event envelopes, redacts configured sensitive keys/common secrets, hashes canonical JSON payloads, and uploads bounded batches. It does not execute submitted code on AgentFlight's API server. Checkpoints use JSON; unsupported values, naive datetimes, non-finite numbers, oversized payloads, and bad hashes fail closed.

```python
import os
from agentflight import AgentFlightClient

with AgentFlightClient(
    "http://localhost:8000",
    bootstrap_token=os.environ["AGENTFLIGHT_BOOTSTRAP_TOKEN"],
) as af:
    project = af.create_project("Invoice debugging")
    # The SDK uses this key in memory for this client instance.
    # Store it in your secret manager if another process needs it.
    agent = af.create_agent(project["id"], "Invoice Assistant")
    capture = af.capture_and_upload(
        graph,
        {"customer_id": "C-104", "question": "latest invoice?"},
        project_id=project["id"],
        agent_id=agent["id"],
        graph_revision="git-sha-or-version",
    )
    timeline = af.get_timeline(capture.run_id)
```

The demo profile is synthetic-only and rejects SDK project/agent/run registration and generic event ingestion. For a trusted local self-host instance, set `AGENTFLIGHT_DEMO_MODE=false`, set a random `AGENTFLIGHT_BOOTSTRAP_TOKEN` of at least 32 characters, and migrate PostgreSQL. Project creation requires that bootstrap header and returns a random project API key once. The SDK sends the key as a bearer token; the database stores only its SHA-256 digest. Keep both bootstrap and project credentials in a secret manager and bind the API to a trusted interface.

## Optional live continuation

The public demo always rejects live inference. The self-host owner can opt in with `AGENTFLIGHT_LIVE_INFERENCE_ENABLED=true`, a server-side `AGENTFLIGHT_OPENAI_API_KEY`, and an `AGENTFLIGHT_LIVE_ADMIN_TOKEN` of at least 32 random characters. No provider key is accepted in API request bodies, persisted, or sent to the frontend. The adapter uses the fixed OpenAI Chat Completions URL, disallows redirects, limits response size, and uses the configured bounded timeout. It does not accept an arbitrary URL or execute user code.

An admin explicitly issues a short-lived, project-bound session through `POST /api/v1/admin/live-sessions`. The returned bearer token is shown once and held only in the caller's process; it expires in at most one hour and is revoked when the API process restarts. A live continuation only accepts a stored checkpoint immediately before the supported graph's `format_answer` node. It performs one fresh model call, labels the result `live_continuation` and `nondeterministic`, and persists a redacted child branch. Tool calls and external writes are never enabled. Each session has a reserved output-token budget and request limit; per-process limits reset on restart and do not aggregate across multiple API replicas.

The replay API only runs the built-in invoice graph from bounded stored events/checkpoints. It rejects extra request fields, does not load arbitrary graph code, and recorded providers never call live tools/models. OS-level isolation is not claimed; deployments should run the API with least privilege and outbound network restrictions when replay-only operation is required.

Event IDs are stable across retries of a captured batch. The API treats a matching event ID, sequence, and envelope metadata/hash as a duplicate; reusing an ID or sequence with changed content returns `409`. Per-run sequences must be contiguous. A batch can contain at most 100 events and 2 MB; each event payload is limited to 1 MB. Runs are limited to 500 events in this version.

OpenTelemetry spans generate the trace/span IDs persisted in envelopes. The SDK uses a local SDK `TracerProvider` only when no provider has been configured by the host application. Span export is not configured here; IDs remain correlated in PostgreSQL. The default checkpoint merge supports overwrite-style LangGraph state updates. Supply `state_snapshot` for graphs that use custom reducers.

Redaction can reduce replay fidelity. The SDK marks affected envelopes, and the hash is computed over the sanitized payload. Review which fields your application must keep before relying on a capture as a replay fixture.

## Offline replay (Milestone 3)

The supported synthetic invoice runner records tool responses as versioned JSON artifacts. It can replay the graph without network access:

```powershell
make replay-fixture
```

The CLI blocks outbound socket connections while replaying and reports expected/actual final-state hashes. In code, `app.services.run_service.execute_recorded_replay` takes fixture recordings and optionally a checkpoint. The lower-level `RecordedProvider` exposes `call_tool` and `model_response`; use record mode only with an explicit local handler, and replay mode never has a handler fallback. A missing response, changed normalized request/settings/schema, altered graph revision, corrupt response hash, or incompatible checkpoint is an error. Semantic node/span context plus an occurrence counter distinguish repeated calls; OTel trace/span IDs are not fingerprint inputs because they vary between runs.

The synthetic invoice graph and demo recording are the supported replay path. Optional live continuation is a separate, explicit nondeterministic experiment; it does not act as a replay fallback. Run `scripts/benchmark_api.py --help` for the bounded synthetic API measurement tool. It creates persisted runs and should only target a disposable database.

## Cloud demo

The static frontend can be deployed separately from the FastAPI service. Set the public build variable `NEXT_PUBLIC_AGENTFLIGHT_API_URL` to the API base URL ending in `/api/v1`, and allow only the Pages production origin in the API CORS setting. The public frontend contains no SDK project credential or provider key. See [deployment guide](deployment.md).
