# AgentFlight

AgentFlight is a self-hostable debugger for stateful AI agents. The synthetic invoice workflow intentionally selects an older invoice. Inspect its trace, replay captured responses offline, fork a compatible checkpoint, compare the changed execution, and export a regression fixture. The public demo requires no AI key.

## Run locally with Docker Compose

Requirements: Docker Engine/Desktop and Docker Compose v2.

```sh
git clone <repository-url>
cd agentflight
docker compose up --build
```

Open the dashboard at <http://localhost:3000>, API docs at <http://localhost:8000/docs>, and health at <http://localhost:8000/api/v1/health>. Compose starts PostgreSQL, applies Alembic migrations, starts FastAPI and the durable replay worker, then serves the static dashboard. The default profile uses synthetic data and does not call an AI provider.

Stop the stack with `docker compose down`. `docker compose down -v` also deletes the local PostgreSQL data volume. Compose's database credentials are local development defaults; do not expose this stack publicly with those values.

If the API is unavailable, choose the explicit read-only fixture explorer. It is labeled as fixture browsing and never runs replay or creates data. The frontend may also run separately:

```sh
cd frontend
npm ci
npm run dev
```

## API development

Requirements: Python 3.12+, `uv`, and PostgreSQL.

```sh
uv sync --project backend --locked
uv run --directory backend --project . alembic upgrade head
uv run --directory backend --project . uvicorn app.main:app --reload
```

Create a synthetic run with `POST /api/v1/demo/runs` and JSON `{"customer_id":"C-104"}`. For a trusted self-host SDK setup, disable demo mode only after configuring a random 32+ character bootstrap token; follow [SDK onboarding](docs/sdk.md). Never use public mode for private trace ingestion.

## Verification commands

```sh
uv run --project backend ruff check --config backend/pyproject.toml backend sdk tests
uv run --directory backend --project . pytest
cd frontend
npm ci
npm run typecheck
npm run lint
npm run build
npx playwright install chromium
npm run test:e2e -- --workers=1
cd ..
docker compose config --quiet
docker compose build api worker frontend
```

`make replay-fixture` runs the offline replay fixture. `make regression` demonstrates buggy/fixed invoice selection. `scripts/benchmark_api.py` measures synthetic HTTP runs and writes them to the configured database; use a disposable database. See [contributing](CONTRIBUTING.md) for development expectations.

## Deployment

See [Cloudflare Pages + Render + Neon deployment guide](docs/deployment.md), [architecture](docs/architecture.md), [replay semantics](docs/replay-semantics.md), [security model](docs/security-model.md), and [release checklist](docs/release-checklist.md). Cloud deployment is prepared but has not been performed or verified. The documented free Render service has no continuously running background worker, so durable replay/branch jobs need an additional worker host before those hosted workflows can be offered.

## Safety and limits

Public demo mode is synthetic-only, rejects private SDK registration/ingestion and live inference, and blocks external writes. Optional live continuation is a separately authorized self-host experiment, disabled by default and nondeterministic. Replay uses the built-in graph and bounded JSON but is not an OS-isolated process. Rate-limit and live-session state is process-local. Review [SECURITY.md](SECURITY.md) before capturing private data.

Dashboard metrics are calculated from records returned by the API; the app does not fabricate token, cost, or duration measurements. Captured screenshots are in [`docs/screenshots`](docs/screenshots/).
