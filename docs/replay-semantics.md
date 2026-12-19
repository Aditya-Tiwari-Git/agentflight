# Replay semantics and safety contract

AgentFlight distinguishes replay from a new experiment:

- **Recorded deterministic replay:** re-execute the supported graph using captured model/tool outputs only. Canonical request fingerprints include normalized arguments, schemas/settings, graph revision, and occurrence context. Missing or mismatched recordings stop with an explicit error. No provider or external tool calls are permitted.
- **Branch replay with override:** restore a compatible checkpoint, validate and replace one selected tool result, preserve the original event history and lineage, then reuse later recordings only on matching fingerprints. Any mismatch stops explicitly.
- **Live continuation:** a separate future feature, labeled nondeterministic and budgeted. It must keep external writes blocked or mocked.

## Milestone 3 implementation

The supported invoice graph calls a `RecordedProvider` for its synthetic customer, invoice, and status tools. Record mode requires an explicit local handler and writes version 1 immutable recordings. Replay mode has no handler fallback and returns only an exact fingerprint match. Missing operations and same-location request mismatches raise distinct errors. Responses are hashed and validated on load; unused records fail completion.

Fingerprints cover provider and operation, normalized arguments or model messages, tool/output schema, model settings, graph revision, semantic node context, schema version, and a per-location occurrence counter. OTel span IDs remain in the event timeline but are omitted from fingerprints because those IDs change on every execution. Repeated identical operations at the same node therefore consume distinct ordered recordings.

Checkpoint restore accepts JSON only and verifies graph revision, serializer version, supported pending node, and canonical state hash before resuming. The checkpointed call ledger restores occurrence counters and marks earlier recordings consumed. The graph then resumes at the validated pending node. No replay provider accepts a live handler.

`make replay-fixture` runs `python -m app.replay_fixture`, which blocks socket connections for the duration of replay and compares the normalized final-state hash against the captured fixture. Replay remains limited to this supported synthetic graph. Redacted production traces may not retain enough request data for replay; retain replay-safe artifacts only under an appropriate data policy. Replay errors/timeouts from arbitrary external providers are not currently captured because no external provider is part of this demo.

## Milestone 4 branch replay

`POST /api/v1/runs/{run_id}/branches` accepts a source checkpoint and one typed invoice-list replacement. It forks at the checkpoint immediately before `get_invoices`, preserves the parent events/checkpoint, writes immutable override metadata, and enqueues a durable PostgreSQL job. The worker claims jobs with `FOR UPDATE SKIP LOCKED`, a 120-second lease, bounded attempts, expired-lease recovery, and terminal failure for deterministic fingerprint errors. Branch events have a distinct OTel trace ID while retaining the original run ID and parent/fork IDs.

The supported invoice branch creates downstream recordings by executing the corrected synthetic path with the replacement response, then runs the fork through replay mode. The old status recording for `INV-001` is excluded; only the freshly captured `INV-009` status fingerprint is supplied. If the old downstream recording is explicitly used, replay raises a fingerprint mismatch. No live calls or external writes are involved.

`GET /api/v1/runs/{run_id}/compare` reports the earliest normalized event difference after the fork, recursive state/output differences, and state hashes. This is the first observable divergence, not proof of causal root cause. `GET /api/v1/runs/{run_id}/branches/{branch_id}/fixture` exports versioned JSON after applying the SDK secret/PII redactor. Redaction may reduce replay fidelity. Regression CLI `python -m app.regression` executes actual buggy and fixed LangGraphs: first-item selection fails the expected `INV-009` assertion; latest-date selection passes under a new graph revision.
