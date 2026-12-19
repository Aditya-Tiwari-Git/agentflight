# AgentFlight implementation status

This checklist follows the dependency order in `codex-master-prompt.md`. A checked item means the deliverable exists. Verification runs and blockers are recorded separately below; unexecuted verification is never reported as passing.

## Milestone 1 — Foundation and synthetic agent

- [x] Inspect the existing repository and source requirements.
- [x] Add persistent engineering/replay-safety rules in root `AGENTS.md`.
- [x] Record architecture, milestones, acceptance criteria, and decisions in repository docs.
- [x] Scaffold the monorepo, pinned dependencies/lockfile, license metadata, contribution/security docs, and developer commands.
- [x] Add PostgreSQL schema/models and first Alembic migration for core entities and append-only event constraints.
- [x] Add Docker Compose with PostgreSQL, API, and separately invokable worker; document environment limitations.
- [x] Implement FastAPI health/readiness, bounded synthetic run creation, PostgreSQL persistence, run listing, and ordered timeline routes.
- [x] Implement a real synthetic LangGraph invoice workflow with 10–15 observable ordered events and no provider keys.
- [x] Add unit and PostgreSQL integration test source for ordered events, checkpoint capture, persistence, and the synthetic wrong-invoice scenario.
- [x] Run available lint, unit tests, and local API startup; record actual results and the PostgreSQL credential blocker below.
- [ ] Verify Alembic upgrade and PostgreSQL integration tests against an authorized AgentFlight database.

## Milestone 2 — SDK, capture, and timeline API

- [x] Add Python SDK, OpenTelemetry trace/span correlation, redaction, versioned envelopes, canonical payload hashes, and idempotent ingestion.
- [x] Capture real LangGraph node/tool outputs and bounded versioned JSON checkpoints; persist immutable event rows.
- [x] Add project/agent/run registration for trusted self-host mode, event detail, paginated run/timeline/checkpoint APIs, and the synthetic seed fixture.
- [x] Add SDK unit tests and PostgreSQL-backed integration test source for persisted events, idempotent retries, conflicts, and checkpoint queries.
- [ ] Verify SDK capture and event/checkpoint persistence end to end against PostgreSQL; blocked here by the local server rejecting the configured `agentflight` credentials.

## Milestone 3 — Offline recorded replay

- [x] Implement supported graph re-execution via strict recorded model/tool providers; replay has no handler fallback.
- [x] Fingerprint normalized tool/model requests, schemas/settings, graph revision, semantic node context, and occurrence; validate response hashes and reject unused recordings.
- [x] Fail closed for missing/mismatched records, corrupt recording hashes, and incompatible/corrupt checkpoints.
- [x] Restore compatible JSON checkpoint state and occurrence ledger, then resume at the validated pending node.
- [x] Regenerate the fixture from the actual LangGraph synthetic run and add the socket-blocked `make replay-fixture` verifier.
- [x] Verify full graph and checkpoint-resumed final-state hashes in network-blocked integration tests.

### Milestone 3 verification evidence

- `uv run --directory backend --project . pytest ../tests/unit ../tests/integration/test_replay.py -q -p no:cacheprovider` passed: **16 passed**.
- `uv run --project backend ruff check --no-cache --config backend/pyproject.toml backend sdk tests` passed after fixing reported formatting/import issues. `--no-cache` is required because this environment denies writing repository `.ruff_cache`.
- `uv run --directory backend --project . python -m app.seed` regenerated `fixtures/invoice_failure/initial-run.json` from the actual graph with tool request/response recordings and checkpoint call ledger.
- `uv run --directory backend --project . python -m app.replay_fixture` passed with socket `connect` and `connect_ex` blocked: expected and replay state hashes both `a84688b624c7717d2e8bce0c40daee432a7c5d58b162e0c20f69cd75b4a7f5b4`; answer was `Invoice INV-001 issued 2025-01-10 is paid.`
- Replay integration tests restored a `get_customer` checkpoint and matched the original final hash. Tests cover missing recording, changed fingerprint, repeated identical tool calls at occurrences 0 and 1, model settings mismatch, corrupt response hash, and graph/serializer/pending-node/state-hash checkpoint failures.
- PostgreSQL-backed milestone 2 persistence remains unverified: the latest `uv run --directory backend --project . pytest ../tests/integration -q -p no:cacheprovider` run reported `10 passed, 3 failed` (the replay/API schema tests passed; DB-dependent tests could not connect because localhost PostgreSQL rejected password authentication for role `agentflight`). Docker is unavailable. Replay evidence does not claim database persistence.

## Milestone 4 — Branching, queue, diff, and regression fixtures

- [x] Add leased/retryable PostgreSQL jobs with atomic `SKIP LOCKED` claims, retry limits, expired-lease recovery, stale-worker attempt guards, and idempotency keys.
- [x] Fork from a compatible checkpoint with one schema-validated invoice-list override; persist branch lineage and immutable override data without mutating source events/checkpoints.
- [x] Generate compatible downstream recordings from a fresh corrected synthetic graph execution; stop on stale downstream request fingerprints.
- [x] Add earliest normalized divergence, recursive state/output differences, and versioned sanitized branch fixture export APIs.
- [x] Add actual buggy/fixed graph regression test and CLI demonstration.
- [x] Add PostgreSQL-backed API integration test source for queue, branch persistence, idempotent request, compare, and export.

### Milestone 4 verification evidence

- `uv run --directory backend --project . pytest ../tests/unit ../tests/integration/test_branching.py ../tests/integration/test_replay.py -q -p no:cacheprovider` passed: **24 passed**. This includes successful corrected branch to `INV-009`, preserved original `INV-001`, first divergence at `get_invoices`, stale downstream fingerprint failure, malformed override rejection, queue lease/retry/stale-worker checks, and network-blocked branch execution.
- `uv run --project backend ruff check --no-cache --config backend/pyproject.toml backend sdk tests` passed: **All checks passed!**
- `uv run --directory backend --project . python -m app.regression` reported buggy selector `INV-001`/assertion false, fixed selector `INV-009`/assertion true, `regression_gate_passed: true`; both outputs came from actual synthetic LangGraph executions.
- `uv run --directory backend --project . python -m app.replay_fixture` passed with network socket methods blocked; regenerated fixture expected and actual state hashes match: `bd8519a5b1824d67fcc273e8a72e853bf0ba72ab71bcd893704ca2be3ec04d32`.
- API import/OpenAPI smoke check passed: `uv run --directory backend --project . python -c "from app.main import app; print(len(app.openapi()['paths']), 'API paths loaded')"` printed `15 API paths loaded`.
- `uv run --directory backend --project . alembic history` passed and shows revisions through `0004_event_trace_id`. `alembic upgrade head` was attempted but could not connect: localhost PostgreSQL rejects password authentication for role `agentflight`.
- Full integration command `uv run --directory backend --project . pytest ../tests/integration -q -p no:cacheprovider --tb=short` reported **14 passed, 4 failed**; all four failures need PostgreSQL and hit the same credential rejection. The new PostgreSQL branch/job endpoint integration test is present but not verified against a live database. Docker is unavailable here.

## Milestone 5 — Frontend foundation and debugger

- [x] Build responsive dashboard shell, local shadcn-style button primitive, accessible navigation, overview, run explorer, and event inspector.
- [x] Connect typed API reads for persisted runs, timelines, and checkpoints plus synthetic run creation; provide explicit read-only fixture browsing on API failure.
- [x] Add run-derived activity chart, searchable/status-filtered/paginated TanStack Table explorer (bounded to the first 100 API results), sequence/timestamp event timeline, React Flow graph, keyboard command palette, theme toggle, resizable inspector, loading/error/empty states, and mobile navigation.
- [x] Add static export, Nginx/Compose frontend container, pinned npm dependencies and lockfile, Playwright checks, developer commands, and inspected screenshots.

### Milestone 5 verification evidence

- `cd frontend && npm install --no-audit --no-fund` completed: `added 479 packages in 2m`; `frontend/package-lock.json` generated. All frontend dependency versions are pinned; the synthetic demo needs no AI service/key.
- `cd frontend && npm run typecheck` passed: `tsc --noEmit` exited 0.
- `cd frontend && npm run lint` passed with no errors after fixing reported warnings.
- `cd frontend && npm run build` passed with Next.js 16.5.1: optimized production build completed, TypeScript passed, and `/` plus `/_not-found` were statically prerendered.
- `cd frontend && npm run test:e2e -- --workers=1` passed: **2 passed**. Playwright 1.66 Chromium verified cold API failure → explicit fixture mode → event payload inspection, dark theme, command palette, responsive navigation, and no horizontal overflow at 390px.
- `uv run --directory backend --project . pytest ../tests/unit -q -p no:cacheprovider` passed: **12 passed**. `uv run --project backend ruff check --no-cache --config backend/pyproject.toml backend sdk tests` passed: `All checks passed!`.
- FastAPI CORS smoke check with `TestClient` passed: `GET /healthz` returned `200` and `Access-Control-Allow-Origin: http://localhost:3000`.
- Inspected actual Playwright screenshots: [light theme](screenshots/agentflight-dashboard-light.png) and [dark theme](screenshots/agentflight-dashboard-dark.png). Both show the selected invoice-selection event, React Flow execution graph, event payload inspector, and fixture-browsing label.
- Initial typecheck/build were blocked by workspace write restrictions on generated files; after build/test execution permission, the static production build passed. The first build caught the monorepo fixture import boundary; Compose's frontend build context now includes the canonical checked-in fixture. Initial browser tests exposed fixture navigation and mobile overflow; both were fixed and rerun successfully.
- Docker is not installed, so Compose images/full stack were not built or started. The frontend code calls the actual FastAPI endpoints, but PostgreSQL-backed dashboard reads and synthetic run creation could not be verified against a working database: local PostgreSQL rejects the configured `agentflight` password (see prior evidence above).
- Overview reports only values derivable from loaded run/event records. Token, cost, and duration charts are omitted because the current API contract does not provide those fields.
- Run list pagination and status/search filtering operate over up to 100 runs returned by the current API request; the UI labels the loaded-set boundary when the API reports additional records. Server-side search/filter parameters are not available yet.

## Milestone 6 — Replay Studio and end-to-end workflows

- [x] Add public landing page, dashboard entry point, synthetic SDK onboarding, responsive workflow navigation, and explicitly read-only bundled fixture browsing.
- [x] Add Replay Studio with checkpoint selection, Monaco JSON editor and schema diagnostics, client/server override validation, recorded replay, durable branch-job polling, branch lineage, and sanitized fixture export.
- [x] Add branch comparison with original/corrected outputs, state hashes, normalized state/output differences, and the backend's first observable divergence marker.
- [x] Add Regression Lab backed by the actual synthetic buggy/fixed LangGraph regression endpoint; fixture mode presents recorded results as evidence and does not claim to execute a fresh run.
- [x] Add backend API support for recorded replay, branch listing/job summaries, richer comparisons, and fresh synthetic regression execution.
- [x] Add Playwright recruiter path and mobile fixture timeline/inspector coverage; capture and inspect the comparison screenshot.

### Milestone 6 verification evidence

- `cd frontend && npm run typecheck` passed (`tsc --noEmit`, exit 0).
- `cd frontend && npm run lint` passed after removing an effect-driven state update; Ruff initially found four import-order errors in backend modules, fixed with Ruff's import sorter, and `uv run ruff check app` passed (`All checks passed!`).
- `cd frontend && npm run build` passed with Next.js 16.5.1; `/` and `/studio` were statically prerendered.
- `cd frontend && npm run test:e2e` passed: **2 passed** in Chromium. The recruiter journey opened the landing page, browsed the outage fixture, verified checkpoint/branch evidence, compared main and corrected outputs, opened Regression Lab, and viewed SDK onboarding. The mobile check opened navigation, inspected a real timeline event, and verified no horizontal overflow at 390px. Two initial mobile selector attempts failed because the test expected an event label that did not match the actual timeline and then matched two events; the selector was corrected to select the first actual `select_invoice` event and the full suite passed.
- Inspected [the actual branch comparison screenshot](screenshots/agentflight-branch-comparison.png). It shows original `INV-001` and corrected `INV-009` final outputs, state hashes, first observable divergence at `get_invoices`, and recursive output/state differences.
- `uv run --project backend pytest tests/unit/test_demo_agent.py -q` passed: **3 passed**. Direct `run_regression()` execution reported buggy selection `INV-001` with assertion false, corrected selection `INV-009` with assertion true, and `regression_gate_passed: true`.
- FastAPI `TestClient` call to `POST /api/v1/demo/regression` returned **200**, `regression_gate_passed: true`, and selections `INV-001` / `INV-009`.
- `uv run --project backend pytest tests/integration/test_api.py -q` reported **2 passed, 4 failed**. All four failures require PostgreSQL and failed because localhost rejected password authentication for role `agentflight`; this includes DB-backed run persistence and branch/job API integration. Docker is unavailable here. Database-connected UI actions therefore still need verification against a working migrated PostgreSQL instance.
- The generated `fixtures/invoice_failure/recruiter-demo.json` contains the actual synthetic source run, corrected checkpoint branch, comparison outputs/differences, and regression evidence. In fixture mode the replay, branch-creation, and regression execution controls are visibly disabled with API-required explanations; no live model/provider is called.
- After correcting the frontend Dockerfile, `docker compose build frontend` passed and `docker compose up --build -d` built and started all four services. `docker compose ps` showed PostgreSQL and API healthy; worker and frontend were running. `GET http://localhost:3000`, `GET http://localhost:8000/api/v1/health` (`database: ready`), and `GET http://localhost:8000/docs` returned HTTP 200. The frontend Docker image build completed its static Next.js export.
- A subsequent host-side API integration run still reported **2 passed, 4 failed** because tests connecting to `localhost:5432` received password authentication failures. Compose API-to-PostgreSQL connectivity itself is verified by its healthy status and the API health response. The host tests appear to reach a different PostgreSQL listener on that port; the Compose services were left running for the user's local demo.

## Milestone 7 — Security and optional live experiments

- [x] Add bootstrap-protected project creation and random project bearer keys; persist only key digests and scope private runs, events, jobs, branches, checkpoints, and comparisons by project.
- [x] Restrict demo mode to the synthetic playground project; generic SDK ingestion and live inference stay disabled on public instances.
- [x] Add request body bounds (including chunked bodies), process-local rate limits, fixed CORS headers, expanded event redaction, and bounded JSON-only replay inputs for the trusted fixed graph.
- [x] Add optional server-side OpenAI-compatible BYOK adapter with fixed URL, no redirects/arbitrary endpoints, bounded response/prompt/token limits, timeout, generic errors, and no provider-key persistence or frontend exposure.
- [x] Add separately admin-issued, short-lived project-bound live sessions, request/token budgets, per-session rate limits, explicit nondeterministic branch events, output redaction, and mocked external writes.
- [x] Add negative tests for public live denial, missing/short authorization, public project isolation, arbitrary-code fields/routes, token budgets, request/rate limits, provider redirects/timeouts/oversize responses, replay input bounds, and secret redaction.
- [x] Apply server-side redaction to every ingested event before persistence; recalculate checkpoint state hashes and envelope hashes after redaction.

### Milestone 7 verification evidence

- `uv run --project backend ruff check backend sdk tests` passed after the ingestion sanitizer change: **All checks passed!**
- `uv run --project backend pytest tests/unit -q` passed: **23 passed** (security middleware, auth/session registry, provider adapter, redaction, rate/budget and request bounds).
- `uv run --project backend pytest tests/unit tests/integration/test_replay.py tests/integration/test_branching.py -q` passed after adding a server-side event-sanitization and checkpoint-hash test: **37 passed, 1 Starlette deprecation warning**. The replay suite blocks socket connections and tests oversized artifact/state rejection.
- `uv run --directory backend --project . alembic history` passed and shows `0005_project_api_credentials` at head.
- Rebuilt with `docker compose up --build -d api worker`; the API applied migration 0005, reports healthy, and returns `database: ready`. The public API created a synthetic run and returned 11 persisted timeline events; a public live-continuation request returned **403**. A separate container-local private API smoke test created two projects/runs: each key listed only its own run, cross-project access returned **404**, missing credentials returned **401**, and the database stored only the API-key digest.
- A container-local live-path test injected a fake provider adapter (no external AI request): project registration and event upload returned **201/202**, an admin-issued session and live continuation returned **201**, the branch was labeled `live_continuation` and `nondeterministic`, token budget dropped from 64 to 52, two events persisted, and an email plus test API token were redacted from stored events.
- `cd frontend && npm run typecheck`, `npm run lint`, and `npm run test:e2e -- --workers=1` passed; Playwright reported **2 passed** after updating SDK onboarding to require the bootstrap token. The frontend Docker service was restarted and returned HTTP **200**; `/api/v1/health` and `/openapi.json` returned **200**.
- No real provider key or external model call was used. The adapter's HTTP contract was verified with `httpx.MockTransport` for fixed host, no redirects, timeout errors, and response bounds.
- Limits: live continuation currently supports only the built-in invoice graph's `format_answer` checkpoint. Rate/session state is process-local and does not aggregate across API replicas. Replay accepts only trusted built-in graph code and bounded JSON; it is not an OS-isolated process/container sandbox. The host-run DB integration test path still has a PostgreSQL authentication mismatch, so DB verification used container-local API checks against Compose's healthy database.
- Server-side ingestion now redacts sensitive fields and common secrets even when an SDK caller omits redaction. Redaction can change replay fidelity for payloads containing PII/secrets; checkpoint state hashes and event payload hashes are recalculated over the persisted redacted values. Provider recordings containing redacted fields may therefore fail closed during replay.

## Milestone 8 — Release readiness

- [x] Prepare Cloudflare Pages static export settings, Render Docker API Blueprint, Neon connection guidance, and current free-tier limits with official provider links.
- [x] Produce the Docker quickstart, CI workflows, deployment guide, SDK onboarding updates, architecture diagrams, security model, measurement-only benchmark script, contributor verification commands, and release checklist.
- [x] Add static/API response security headers and API `no-store`; add a unit assertion for API security headers.
- [ ] Verify clean-clone Docker build and run with zero AI keys; current Docker daemon is unavailable in this environment.
- [ ] Run DB integration tests against a working PostgreSQL instance; host port 5432 rejects the configured `agentflight` password and Docker could not start an isolated database.
- [ ] Observe the new GitHub Actions workflows on a hosted run; they were authored but no remote CI run was triggered or observed.
- [ ] Complete manual accessibility review, clean-clone walkthrough, and cloud provider setup/verification. No deployment has been performed.

### Milestone 8 verification evidence (2026-12-19)

- `uv run --project backend ruff check --config backend/pyproject.toml backend sdk tests scripts` passed: **All checks passed!** Ruff identified and auto-fixed nine existing import-order issues before the final clean run.
- `uv run --directory backend --project . pytest ../tests/unit ../tests/integration/test_replay.py ../tests/integration/test_branching.py -q` passed: **38 passed, 1 Starlette deprecation warning**. This excludes DB-backed `test_api.py` cases.
- Full backend command `uv run --directory backend --project . pytest -q` ran: **39 passed, 6 failed** before the final security-header test was added. All six failures are DB-backed API tests and fail because localhost PostgreSQL at port 5432 rejects password authentication for `agentflight`.
- `uv run --directory backend --project . python -m app.replay_fixture` passed offline: expected and actual final-state hashes both `bd8519a5b1824d67fcc273e8a72e853bf0ba72ab71bcd893704ca2be3ec04d32`; outbound socket connections were blocked.
- `uv run --directory backend --project . python ..\scripts\benchmark_api.py --help` passed without writing any runs.
- In `frontend/`, `npm run typecheck`, `npm run lint`, `npm run build`, and `npm run test:e2e -- --workers=1` passed. Playwright reported **2 passed**; the production build prerendered `/`, `/_not-found`, and `/studio`. The static export was rebuilt after adding Cloudflare `_headers`.
- `docker compose config --quiet` passed. `docker compose build api worker frontend` and an isolated DB startup were attempted but failed because Docker could not connect to `npipe:////./pipe/dockerDesktopLinuxEngine` (Docker Desktop Linux engine unavailable). No M8 container build or clean-clone Compose run is claimed.
- Free-tier facts were checked against provider documentation on 2026-12-19 and recorded in [deployment.md](deployment.md): [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [Render free instances](https://render.com/docs/free), [Neon pricing](https://neon.com/pricing). No Cloudflare, Render, or Neon account was configured and no deployment was made.
- Render free has no continuously running background worker; the deployment guide explicitly states that durable replay/branch jobs will remain queued in the free API-only topology. A separately hosted always-on worker is needed to offer those workflows.

## Current environment and verification

- Initial repository inspection found only `docs/product-spec.md` and `docs/codex-master-prompt.md`.
- Environment probes: `uv 0.11.23`, CPython 3.13.14 via uv, Node 24.13.0, and npm.cmd 11.14.1 are available. The Windows Store `python.exe` alias is inaccessible. Docker is not installed.
- `uv sync --project backend` succeeded after approved network access, installed 71 locked packages into a temp environment, and generated `backend/uv.lock`. `uv lock --check --project backend` passed.
- `uv run --project backend ruff check --config backend/pyproject.toml backend sdk tests` passed: `All checks passed!`.
- `uv run --directory backend --project . pytest ../tests/unit -q -p no:cacheprovider` passed: `8 passed`.
- `uv run --directory backend --project . pytest ../tests/integration -q -p no:cacheprovider` ran: `2 passed, 3 failed`. Database-dependent cases failed because `localhost:5432` rejected password authentication for role `agentflight`; public-mode/schema cases passed.
- `uv run --project backend --directory backend alembic upgrade head` reached PostgreSQL but failed with the same password-authentication error. No migration or event persistence was verified against that server.
- Uvicorn started with `uv run --directory backend --project . uvicorn app.main:app --host 127.0.0.1 --port 8000`. `GET /healthz` returned 200 and `/openapi.json` returned 200. Database readiness returned 503 due the rejected credentials. The server was stopped after these checks.
- The seed command generated `fixtures/invoice_failure/initial-run.json` from the actual LangGraph graph: 11 ordered events, selected invoice `INV-001`, and an OpenTelemetry trace ID.
- No `.env` or `AGENTFLIGHT_DATABASE_URL` is configured. No standalone type checker is configured. Docker Compose and real PostgreSQL persistence remain unverified until a database with usable credentials is available.
- Automatic review rejected deleting/replacing `0001_initial.py` because that could break migration history. The original migration was retained; `0002_event_redaction_flag.py` is additive and guarded for fresh and existing v1 schemas.
