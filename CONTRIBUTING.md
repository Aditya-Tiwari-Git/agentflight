# Contributing

AgentFlight is an open-source project. Start with `AGENTS.md`, `docs/codex-master-prompt.md`, and `docs/implementation-status.md` before changing behavior.

## Development

- Python 3.12+, `uv`, and Docker Compose are the supported local backend toolchain.
- Run `make setup`, `docker compose up --build`, `make test`, and `make lint` before proposing backend changes when those tools are available.
- Add tests for replay semantics, persistence constraints, safety behavior, and user-visible workflows. Record checks that could not run and their exact blockers.
- Keep sample data synthetic. Never add credentials, real customer data, live provider dependencies, or external writes to the demo.
- Keep Python/Node dependencies pinned and update their lockfiles when dependency definitions change.

## Local verification

From the repository root, run the checks supported by your environment:

```sh
uv sync --project backend --locked
uv run --project backend ruff check --config backend/pyproject.toml backend sdk tests
uv run --directory backend --project . alembic upgrade head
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

Database integration tests need PostgreSQL at `AGENTFLIGHT_DATABASE_URL`. Playwright needs Chromium. GitHub Actions runs backend/Postgres checks, frontend/browser checks, and image builds. Report skipped commands with their exact tool/environment blocker; never mark them passing by inference.

## Changes

Keep pull requests focused and document API/data model changes. Do not claim test results, benchmark numbers, or deployment status that were not verified.

## Benchmarking

`python scripts/benchmark_api.py --base-url http://localhost:8000/api/v1 --runs 5` creates synthetic runs and reads their timelines. Use a disposable database, avoid concurrent load, and publish only output from the specific machine and invocation; this is a measurement probe, not a performance guarantee.
