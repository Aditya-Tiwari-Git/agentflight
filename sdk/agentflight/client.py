"""HTTP client for self-hosted AgentFlight project, run, ingestion, and timeline APIs."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx
from opentelemetry import trace

from agentflight.events import EventEnvelope
from agentflight.tracing import AgentFlightTracer, CapturedRun


class AgentFlightClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 10.0,
        api_key: str | None = None,
        bootstrap_token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        if http_client is not None and transport is not None:
            raise ValueError("Pass either http_client or transport, not both")
        self._owns_http = http_client is None
        self._bootstrap_token = bootstrap_token
        self._http = http_client or httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            headers={
                "User-Agent": "agentflight-sdk/0.2.0",
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
            },
        )
        if api_key:
            self._http.headers["Authorization"] = f"Bearer {api_key}"
        self.tracer = trace.get_tracer("agentflight.sdk.client", "0.2.0")

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> AgentFlightClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def create_project(self, name: str) -> dict[str, Any]:
        with self.tracer.start_as_current_span("agentflight.api.create_project"):
            headers = (
                {"X-AgentFlight-Bootstrap-Token": self._bootstrap_token}
                if self._bootstrap_token
                else {}
            )
            response = self._http.post(
                "/api/v1/projects", json={"name": name}, headers=headers
            )
            response.raise_for_status()
            result = response.json()
            api_key = result.get("api_key")
            if isinstance(api_key, str):
                self._http.headers["Authorization"] = f"Bearer {api_key}"
            return result

    def create_agent(
        self, project_id: str, name: str, *, framework: str = "langgraph"
    ) -> dict[str, Any]:
        with self.tracer.start_as_current_span("agentflight.api.create_agent"):
            response = self._http.post(
                "/api/v1/agents",
                json={"project_id": project_id, "name": name, "framework": framework},
            )
            response.raise_for_status()
            return response.json()

    def register_run(self, project_id: str, agent_id: str, capture: CapturedRun) -> dict[str, Any]:
        with self.tracer.start_as_current_span(
            "agentflight.api.register_run",
            attributes={"agentflight.run_id": capture.run_id},
        ):
            response = self._http.post(
                "/api/v1/runs",
                json={
                    "id": capture.run_id,
                    "project_id": project_id,
                    "agent_id": agent_id,
                    "trace_id": capture.trace_id,
                    "branch_id": capture.branch_id,
                    "started_at": capture.events[0].timestamp.isoformat(),
                },
            )
            response.raise_for_status()
            return response.json()

    def ingest_events(
        self,
        run_id: str,
        events: Sequence[EventEnvelope],
        *,
        batch_size: int = 50,
    ) -> list[dict[str, Any]]:
        if not 1 <= batch_size <= 100:
            raise ValueError("batch_size must be between 1 and 100")
        responses = []
        for start in range(0, len(events), batch_size):
            batch = events[start : start + batch_size]
            with self.tracer.start_as_current_span(
                "agentflight.api.ingest_events",
                attributes={"agentflight.run_id": run_id, "agentflight.batch_size": len(batch)},
            ):
                response = self._http.post(
                    f"/api/v1/runs/{run_id}/events",
                    json={"events": [event.model_dump(mode="json") for event in batch]},
                )
                response.raise_for_status()
                responses.append(response.json())
        return responses

    def get_run(self, run_id: str) -> dict[str, Any]:
        response = self._http.get(f"/api/v1/runs/{run_id}")
        response.raise_for_status()
        return response.json()

    def get_timeline(
        self, run_id: str, *, branch_id: str | None = None, offset: int = 0, limit: int = 100
    ) -> dict[str, Any]:
        response = self._http.get(
            f"/api/v1/runs/{run_id}/timeline",
            params={"branch_id": branch_id, "offset": offset, "limit": limit},
        )
        response.raise_for_status()
        return response.json()

    def get_checkpoints(
        self, run_id: str, *, branch_id: str | None = None, offset: int = 0, limit: int = 100
    ) -> dict[str, Any]:
        response = self._http.get(
            f"/api/v1/runs/{run_id}/checkpoints",
            params={"branch_id": branch_id, "offset": offset, "limit": limit},
        )
        response.raise_for_status()
        return response.json()

    def capture_and_upload(
        self,
        graph: Any,
        inputs: dict[str, Any],
        *,
        project_id: str,
        agent_id: str,
        graph_revision: str,
        tracer: AgentFlightTracer | None = None,
        **capture_options: Any,
    ) -> CapturedRun:
        capture = (tracer or AgentFlightTracer()).capture_graph(
            graph,
            inputs,
            graph_revision=graph_revision,
            **capture_options,
        )
        self.register_run(project_id, agent_id, capture)
        self.ingest_events(capture.run_id, capture.events)
        return capture
