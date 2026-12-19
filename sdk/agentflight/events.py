"""Versioned event envelope and canonical JSON helpers shared by SDK clients."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_EVENT_PAYLOAD_BYTES = 1_000_000
TRACE_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
SPAN_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def normalize_json(value: Any) -> Any:
    """Convert supported values to JSON without lossy repr/pickle fallbacks."""
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite numbers are not valid event data")
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not supported in event data")
        return value.astimezone(UTC).isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return normalize_json(value.value)
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("Event object keys must be strings")
        return {key: normalize_json(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [normalize_json(item) for item in value]
    raise TypeError(f"Unsupported event value type: {type(value).__name__}")


class EventEnvelope(BaseModel):
    """Canonical version 1 event transported by the SDK and persisted by the API."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(default_factory=lambda: f"evt_{uuid4().hex}", min_length=1, max_length=80)
    schema_version: Literal[1] = 1
    run_id: str = Field(min_length=1, max_length=80)
    branch_id: str = Field(min_length=1, max_length=80)
    sequence: int = Field(ge=1)
    trace_id: str = Field(pattern=TRACE_ID_PATTERN.pattern)
    span_id: str = Field(pattern=SPAN_ID_PATTERN.pattern)
    parent_span_id: str | None = Field(default=None, pattern=SPAN_ID_PATTERN.pattern)
    event_type: str = Field(min_length=1, max_length=40)
    node_name: str = Field(min_length=1, max_length=80)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    payload: dict[str, Any]
    redaction_applied: bool = False
    payload_hash: str = Field(default="", pattern=r"^[0-9a-f]{64}$|^$")

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Event timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("trace_id")
    @classmethod
    def trace_id_must_be_nonzero(cls, value: str) -> str:
        if int(value, 16) == 0:
            raise ValueError("trace_id must be a valid nonzero OpenTelemetry ID")
        return value

    @field_validator("span_id", "parent_span_id")
    @classmethod
    def span_id_must_be_nonzero(cls, value: str | None) -> str | None:
        if value is not None and int(value, 16) == 0:
            raise ValueError("span IDs must be valid nonzero OpenTelemetry IDs")
        return value

    @field_validator("payload")
    @classmethod
    def payload_must_fit_limit(cls, value: dict[str, Any]) -> dict[str, Any]:
        normalized = normalize_json(value)
        encoded = canonical_json(normalized).encode("utf-8")
        if len(encoded) > MAX_EVENT_PAYLOAD_BYTES:
            raise ValueError("Event payload exceeds the 1 MB limit")
        return normalized

    @model_validator(mode="after")
    def validate_hash(self) -> EventEnvelope:
        expected = canonical_hash(self.payload)
        if self.payload_hash and self.payload_hash != expected:
            raise ValueError("payload_hash does not match the canonical payload")
        object.__setattr__(self, "payload_hash", expected)
        return self


def make_event(**fields: Any) -> EventEnvelope:
    return EventEnvelope.model_validate(fields)
