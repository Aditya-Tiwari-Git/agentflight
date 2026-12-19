from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from agentflight.events import EventEnvelope, canonical_json
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EventBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[EventEnvelope] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_batch(self) -> EventBatchRequest:
        event_ids = [event.event_id for event in self.events]
        sequences = [event.sequence for event in self.events]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("event_id values must be unique within a batch")
        if sequences != sorted(set(sequences)):
            raise ValueError("event sequences must be strictly increasing")
        terminal = [
            index
            for index, event in enumerate(self.events)
            if event.event_type in {"run.completed", "run.failed"}
        ]
        if len(terminal) > 1 or (terminal and terminal[0] != len(self.events) - 1):
            raise ValueError("A terminal run event must occur once at the end of a batch")
        encoded = canonical_json(
            [event.model_dump(mode="json") for event in self.events]
        ).encode("utf-8")
        if len(encoded) > 2_000_000:
            raise ValueError("Event batch exceeds the 2 MB limit")
        return self


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    name: str = Field(min_length=1, max_length=120)
    framework: str = Field(default="langgraph", min_length=1, max_length=40)


class RunRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=lambda: f"run_{uuid4().hex[:12]}", min_length=1, max_length=80)
    project_id: UUID
    agent_id: UUID
    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    branch_id: str | None = Field(default=None, min_length=1, max_length=80)
    started_at: datetime | None = None

    @field_validator("started_at")
    @classmethod
    def started_at_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("started_at must include a timezone")
        return value


class CheckpointPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    checkpoint_id: str = Field(min_length=1, max_length=80)
    graph_revision: str = Field(min_length=1, max_length=80)
    serializer_version: int = Field(ge=1)
    pending_node: str | None = Field(default=None, max_length=80)
    state: dict[str, Any]
    state_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class RunSummary(BaseModel):
    id: str
    status: str
    trace_id: str
    event_count: int
    final_output: dict[str, Any]


class DemoRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str = Field(default="C-104", pattern="^C-104$")
    question: Literal[
        "What is my latest invoice's payment status?"
    ] = "What is my latest invoice's payment status?"


class InvoiceOverrideItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^INV-[0-9]{3}$")
    issued_at: date
    payment_status: Literal["paid", "pending", "failed"]
    total: float = Field(gt=0, le=1_000_000)


class BranchForkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checkpoint_id: str = Field(min_length=1, max_length=80)
    target_operation: Literal["invoices.list"] = "invoices.list"
    replacement: list[InvoiceOverrideItem] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_invoice_ids(self) -> BranchForkRequest:
        ids = [invoice.id for invoice in self.replacement]
        if len(ids) != len(set(ids)):
            raise ValueError("replacement invoice IDs must be unique")
        return self


class RecordedReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_id: str | None = Field(default=None, min_length=1, max_length=80)
    checkpoint_id: str | None = Field(default=None, min_length=1, max_length=80)


class LiveSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID


class LiveContinuationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_id: str = Field(min_length=1, max_length=80)
    checkpoint_id: str = Field(min_length=1, max_length=80)
    max_tokens: int = Field(default=128, ge=1, le=512)
