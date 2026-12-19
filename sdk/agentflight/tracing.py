"""OpenTelemetry-correlated capture for LangGraph stream updates."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import ProxyTracerProvider

from agentflight.events import EventEnvelope, canonical_hash, normalize_json
from agentflight.redaction import redact

NODE_OUTPUT = "node.completed"


def _ensure_provider() -> None:
    if isinstance(trace.get_tracer_provider(), ProxyTracerProvider):
        trace.set_tracer_provider(TracerProvider())


@dataclass(frozen=True)
class CapturedRun:
    run_id: str
    branch_id: str
    trace_id: str
    status: str
    events: tuple[EventEnvelope, ...]
    final_state: dict[str, Any]


class AgentFlightTracer:
    """Capture node updates, OTel IDs, and safe JSON checkpoints from a graph.

    Checkpoint snapshots use overwrite-style merging of streamed node updates.
    Graphs with custom reducers should pass a `state_snapshot` callback that
    returns the authoritative state after each update.
    """

    def __init__(self, *, redact_payloads: bool = True) -> None:
        _ensure_provider()
        self.tracer = trace.get_tracer("agentflight.sdk", "0.2.0")
        self.redact_payloads = redact_payloads

    def capture_graph(
        self,
        graph: Any,
        inputs: dict[str, Any],
        *,
        run_id: str | None = None,
        branch_id: str | None = None,
        graph_revision: str,
        event_types: Mapping[str, str] | None = None,
        pending_nodes: Mapping[str, str | None] | None = None,
        state_snapshot: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    ) -> CapturedRun:
        run_id = run_id or f"run_{uuid4().hex[:12]}"
        branch_id = branch_id or f"{run_id}:main"
        safe_inputs, inputs_redacted = self._safe(inputs)
        state: dict[str, Any] = dict(safe_inputs)
        events: list[EventEnvelope] = []

        with self.tracer.start_as_current_span(
            "agentflight.run",
            attributes={"agentflight.run_id": run_id, "agentflight.branch_id": branch_id},
        ) as run_span:
            root_context = run_span.get_span_context()
            if not root_context.is_valid:
                raise RuntimeError("OpenTelemetry returned an invalid run span context")
            trace_id = f"{root_context.trace_id:032x}"
            sequence = 0

            def emit(
                event_type: str,
                node_name: str,
                payload: dict[str, Any],
                *,
                span_id: str,
                parent_span_id: str | None,
                redaction_applied: bool = False,
            ) -> None:
                nonlocal sequence
                sequence += 1
                safe_payload, was_redacted = self._safe(payload)
                events.append(EventEnvelope(
                    run_id=run_id,
                    branch_id=branch_id,
                    sequence=sequence,
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=parent_span_id,
                    event_type=event_type,
                    node_name=node_name,
                    payload={**safe_payload, "graph_revision": graph_revision},
                    redaction_applied=(
                        was_redacted
                        or redaction_applied
                        or (event_type == "run.started" and inputs_redacted)
                    ),
                ))

            root_span_id = f"{root_context.span_id:016x}"
            emit(
                "run.started",
                "input",
                {"input": safe_inputs},
                span_id=root_span_id,
                parent_span_id=None,
            )

            for update in graph.stream(inputs, stream_mode="updates"):
                for node_name, raw_delta in update.items():
                    with self.tracer.start_as_current_span(
                        f"agentflight.node.{node_name}",
                        attributes={
                            "agentflight.run_id": run_id,
                            "agentflight.node_name": node_name,
                        },
                    ) as node_span:
                        node_context = node_span.get_span_context()
                        node_span_id = f"{node_context.span_id:016x}"
                        normalized_delta = normalize_json(raw_delta)
                        if state_snapshot is None:
                            state.update(normalized_delta)
                        else:
                            state = normalize_json(state_snapshot(state, normalized_delta))
                        emit(
                            (event_types or {}).get(node_name, NODE_OUTPUT),
                            node_name,
                            {"output": normalized_delta},
                            span_id=node_span_id,
                            parent_span_id=root_span_id,
                        )
                        if node_name in (pending_nodes or {}):
                            snapshot, snapshot_redacted = self._safe(state)
                            emit(
                                "checkpoint.saved",
                                node_name,
                                {
                                    "checkpoint_id": f"cp_{uuid4().hex}",
                                    "graph_revision": graph_revision,
                                    "serializer_version": 1,
                                    "pending_node": (pending_nodes or {})[node_name],
                                    "state": snapshot,
                                    "state_hash": canonical_hash(snapshot),
                                },
                                span_id=node_span_id,
                                parent_span_id=root_span_id,
                                redaction_applied=snapshot_redacted,
                            )

            final_state, final_redacted = self._safe(state)
            emit(
                "run.completed",
                "output",
                {"final_state": final_state},
                span_id=root_span_id,
                parent_span_id=None,
                redaction_applied=final_redacted,
            )

        return CapturedRun(
            run_id=run_id,
            branch_id=branch_id,
            trace_id=trace_id,
            status="completed",
            events=tuple(events),
            final_state=final_state,
        )

    def _safe(self, value: Any) -> tuple[Any, bool]:
        normalized = normalize_json(value)
        if self.redact_payloads:
            return redact(normalized)
        return normalized, False
