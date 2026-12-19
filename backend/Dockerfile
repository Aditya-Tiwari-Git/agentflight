FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.23 /uv /uvx /bin/
WORKDIR /app
COPY sdk ./sdk
COPY backend ./backend
RUN uv sync --project backend --locked --no-dev
ENV PATH="/app/backend/.venv/bin:${PATH}"
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
