"""Strict, provider-free recorded execution primitives for the supported demo graph."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from agentflight.events import canonical_hash, normalize_json
from pydantic import BaseModel, ConfigDict, Field, model_validator

RECORDING_SCHEMA_VERSION = 1


class ReplayError(RuntimeError):
    """Base class for explicit replay failures."""


class MissingRecordingError(ReplayError):
    pass


class FingerprintMismatchError(ReplayError):
    pass


class IncompatibleCheckpointError(ReplayError):
    pass


class ReplayRecording(BaseModel):
    """One immutable response keyed by the complete canonical operation request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = RECORDING_SCHEMA_VERSION
    kind: Literal["tool", "model"]
    provider: str = Field(min_length=1, max_length=120)
    operation: str = Field(min_length=1, max_length=120)
    graph_revision: str = Field(min_length=1, max_length=120)
    span_context: str = Field(min_length=1, max_length=200)
    occurrence: int = Field(ge=0)
    request: dict[str, Any]
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    response: Any
    response_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def response_hash_is_valid(self) -> ReplayRecording:
        if canonical_hash(self.response) != self.response_hash:
            raise ValueError("recording response hash does not match")
        expected = request_fingerprint(
            kind=self.kind,
            provider=self.provider,
            operation=self.operation,
            request=self.request,
            graph_revision=self.graph_revision,
            span_context=self.span_context,
            occurrence=self.occurrence,
        )
        if expected != self.fingerprint:
            raise ValueError("recording request fingerprint does not match")
        return self


def request_fingerprint(
    *, kind: Literal["tool", "model"], provider: str, operation: str,
    request: dict[str, Any], graph_revision: str, span_context: str, occurrence: int,
) -> str:
    """Hash normalized request, schemas/settings and semantic call location.

    Semantic node context is stable across runs; ephemeral OTel span IDs are deliberately
    excluded so they can correlate a trace without making exact replay impossible.
    """
    canonical_request = normalize_json({
        "schema_version": RECORDING_SCHEMA_VERSION,
        "kind": kind,
        "provider": provider,
        "operation": operation,
        "request": request,
        "graph_revision": graph_revision,
        "span_context": span_context,
        "occurrence": occurrence,
    })
    return canonical_hash(canonical_request)


class RecordedProvider:
    """Record handler outputs once, or replay exact fingerprints without any handler."""

    def __init__(
        self, *, mode: Literal["record", "replay"], graph_revision: str,
        recordings: list[ReplayRecording | dict[str, Any]] | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> None:
        self.mode = mode
        self.graph_revision = graph_revision
        self.overrides = {key: normalize_json(value) for key, value in (overrides or {}).items()}
        self.recordings = [
            item if isinstance(item, ReplayRecording) else ReplayRecording.model_validate(item)
            for item in (recordings or [])
        ]
        self._by_fingerprint: dict[str, ReplayRecording] = {}
        for recording in self.recordings:
            if recording.fingerprint in self._by_fingerprint:
                raise ReplayError("duplicate recording fingerprint")
            self._by_fingerprint[recording.fingerprint] = recording
        self._occurrences: defaultdict[tuple[str, str, str, str], int] = defaultdict(int)
        self._consumed: set[str] = set()

    def seed_occurrences(self, calls: list[dict[str, Any]]) -> None:
        """Restore counters from checkpointed call metadata before resuming the graph."""
        for call in calls:
            key = (call["kind"], call["provider"], call["operation"], call["span_context"])
            recording = self._by_fingerprint.get(call["fingerprint"])
            if recording is None:
                raise MissingRecordingError(
                    f"checkpoint call has no recording for {call['operation']}"
                )
            if (
                recording.occurrence != call["occurrence"]
                or recording.graph_revision != call["graph_revision"]
                or recording.request != call["request"]
                or recording.response_hash != call["response_hash"]
                or recording.response != call["response"]
            ):
                raise FingerprintMismatchError(
                    f"checkpoint call metadata does not match {call['operation']} recording"
                )
            self._occurrences[key] = max(self._occurrences[key], call["occurrence"] + 1)
            self._consumed.add(call["fingerprint"])

    def call_tool(
        self, operation: str, arguments: dict[str, Any], *, span_context: str,
        handler: Any | None = None, schema: dict[str, Any] | None = None,
        response_schema: dict[str, Any] | None = None,
        provider: str = "agentflight.synthetic",
    ) -> tuple[Any, dict[str, Any]]:
        return self._call(
            kind="tool", provider=provider, operation=operation,
            request={
                "arguments": normalize_json(arguments),
                "tool_schema": schema or {},
                "response_schema": response_schema or {},
            },
            span_context=span_context, handler=handler,
        )

    def model_response(
        self, operation: str, *, messages: list[dict[str, Any]], settings: dict[str, Any],
        span_context: str, handler: Any | None = None,
        schema: dict[str, Any] | None = None, provider: str = "agentflight.synthetic",
    ) -> tuple[Any, dict[str, Any]]:
        return self._call(
            kind="model", provider=provider, operation=operation,
            request={"messages": normalize_json(messages), "settings": normalize_json(settings),
                     "schema": schema or {}},
            span_context=span_context, handler=handler,
        )

    def _call(
        self, *, kind: Literal["tool", "model"], provider: str, operation: str,
        request: dict[str, Any], span_context: str, handler: Any | None,
    ) -> tuple[Any, dict[str, Any]]:
        key = (kind, provider, operation, span_context)
        occurrence = self._occurrences[key]
        self._occurrences[key] += 1
        fingerprint = request_fingerprint(
            kind=kind, provider=provider, operation=operation, request=request,
            graph_revision=self.graph_revision, span_context=span_context,
            occurrence=occurrence,
        )
        if self.mode == "replay":
            recording = self._by_fingerprint.get(fingerprint)
            if recording is None:
                candidates = [r for r in self.recordings if
                              (r.kind, r.provider, r.operation, r.span_context, r.occurrence)
                              == (*key, occurrence)]
                if candidates:
                    raise FingerprintMismatchError(
                        f"request fingerprint mismatch for {kind} {operation} at {span_context}"
                    )
                raise MissingRecordingError(
                    "missing recording for "
                    f"{kind} {operation} at {span_context} occurrence {occurrence}"
                )
            self._consumed.add(fingerprint)
            response = self.overrides.get(fingerprint, recording.response)
            return normalize_json(response), {
                "kind": kind, "provider": provider, "operation": operation,
                "span_context": span_context, "occurrence": occurrence,
                "fingerprint": fingerprint, "request": recording.request,
                "response": response, "response_hash": canonical_hash(response),
                "graph_revision": recording.graph_revision,
                "overridden": fingerprint in self.overrides,
            }
        if handler is None:
            raise ReplayError("record mode requires an explicit synthetic handler")
        response = normalize_json(handler())
        recording = ReplayRecording(
            kind=kind, provider=provider, operation=operation,
            graph_revision=self.graph_revision, span_context=span_context,
            occurrence=occurrence, request=request, fingerprint=fingerprint,
            response=response, response_hash=canonical_hash(response),
        )
        self.recordings.append(recording)
        self._by_fingerprint[fingerprint] = recording
        self._consumed.add(fingerprint)
        return response, {
            "kind": kind, "provider": provider, "operation": operation,
            "span_context": span_context, "occurrence": occurrence,
            "fingerprint": fingerprint, "request": request, "response": response,
            "response_hash": recording.response_hash, "graph_revision": self.graph_revision,
            "overridden": False,
        }

    def assert_complete(self) -> None:
        unused = set(self._by_fingerprint) - self._consumed
        if unused:
            raise ReplayError(f"{len(unused)} recording(s) were not consumed")


def restore_checkpoint(
    checkpoint: dict[str, Any], *, graph_revision: str,
    supported_nodes: set[str], serializer_version: int = 1,
) -> dict[str, Any]:
    """Validate a JSON checkpoint before use; never deserialize executable objects."""
    try:
        if checkpoint["graph_revision"] != graph_revision:
            raise IncompatibleCheckpointError("checkpoint graph revision is incompatible")
        if checkpoint["serializer_version"] != serializer_version:
            raise IncompatibleCheckpointError("checkpoint serializer version is incompatible")
        pending = checkpoint["pending_node"]
        if pending not in supported_nodes:
            raise IncompatibleCheckpointError("checkpoint pending node is unsupported")
        state = normalize_json(checkpoint["state"])
        if canonical_hash(state) != checkpoint["state_hash"]:
            raise IncompatibleCheckpointError("checkpoint state hash is invalid")
        if not isinstance(state, dict):
            raise IncompatibleCheckpointError("checkpoint state must be an object")
        return {"pending_node": pending, "state": state}
    except IncompatibleCheckpointError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise IncompatibleCheckpointError("checkpoint is malformed") from exc
