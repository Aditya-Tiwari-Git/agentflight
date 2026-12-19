"""Bounds and validates untrusted JSON artifacts before trusted fixed-graph replay."""

from __future__ import annotations

from typing import Any

from agentflight.events import canonical_json

MAX_REPLAY_ARTIFACT_BYTES = 2_000_000
MAX_REPLAY_RECORDINGS = 64
MAX_REPLAY_STATE_BYTES = 1_000_000


class ReplaySandboxError(ValueError):
    """Replay input was not bounded JSON for the supported graph runner."""


def validate_replay_inputs(
    recordings: list[dict[str, Any]], initial_state: dict[str, Any] | None
) -> None:
    if len(recordings) > MAX_REPLAY_RECORDINGS:
        raise ReplaySandboxError("recording_count_limit_exceeded")
    try:
        artifact_bytes = len(canonical_json(recordings).encode("utf-8"))
        state_bytes = len(canonical_json(initial_state or {}).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise ReplaySandboxError("replay_artifact_is_not_safe_json") from exc
    if artifact_bytes > MAX_REPLAY_ARTIFACT_BYTES:
        raise ReplaySandboxError("replay_artifact_size_limit_exceeded")
    if state_bytes > MAX_REPLAY_STATE_BYTES:
        raise ReplaySandboxError("replay_state_size_limit_exceeded")
