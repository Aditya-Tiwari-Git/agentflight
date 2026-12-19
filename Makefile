.PHONY: setup demo test lint seed replay-fixture regression worker frontend frontend-build frontend-test
setup:
	uv sync --project backend --locked
demo:
	uv run --directory backend --project . alembic upgrade head
	uv run --directory backend --project . uvicorn app.main:app --reload
test:
	uv run --directory backend --project . alembic upgrade head
	uv run --directory backend --project . pytest
lint:
	uv run --project backend ruff check --config backend/pyproject.toml backend tests
seed:
	uv run --directory backend --project . python -m app.seed
replay-fixture:
	uv run --directory backend --project . python -m app.replay_fixture
regression:
	uv run --directory backend --project . python -m app.regression
worker:
	uv run --directory backend --project . python -m app.worker
frontend:
	cd frontend && npm run dev
frontend-build:
	cd frontend && npm run build
frontend-test:
	cd frontend && npm run test:e2e
