# Event envelope, schema version 1

The SDK sends a strict JSON `EventEnvelope` to `POST /api/v1/runs/{run_id}/events`:

```json
{
  "event_id": "evt_5b1d...",
  "schema_version": 1,
  "run_id": "run_123",
  "branch_id": "run_123:main",
  "sequence": 2,
  "trace_id": "32 lowercase hexadecimal characters",
  "span_id": "16 lowercase hexadecimal characters",
  "parent_span_id": "16 lowercase hexadecimal characters",
  "event_type": "node.completed",
  "node_name": "retrieve",
  "timestamp": "UTC RFC 3339 timestamp",
  "payload": {"output": {"document_ids": ["synthetic-doc-1"]}},
  "redaction_applied": false,
  "payload_hash": "SHA-256 of canonical JSON payload"
}
```

Canonical JSON sorts object keys, omits insignificant whitespace, preserves Unicode, and rejects NaN/infinity. `payload_hash` covers the event payload; duplicate identity checks also compare event ID, run/branch, sequence, trace/span relationship, type, node, timestamp, schema version, and redaction flag. A byte-identical retry is accepted as a duplicate. Reusing an event ID or sequence for changed content returns `409`.

Events are stored append-only. PostgreSQL enforces unique `(run_id, branch_id, sequence)` and event ID primary keys; a trigger rejects event updates and deletes. Ingestion locks the run row, accepts contiguous increasing sequences, and stores each accepted batch and its checkpoint rows in one transaction. Repeated batches are idempotent at the event level.

Each request contains 1–100 events, is bounded to 2 MB, and each payload is bounded to 1 MB. Per-run event count is capped at 500. Timeline and checkpoint endpoints order by sequence and expose `offset`, `limit`, `total`, and `next_offset` where applicable. Timestamps are timezone-aware UTC; sequence is authoritative for ordering.

`checkpoint.saved` payloads contain `checkpoint_id`, `graph_revision`, `serializer_version`, `pending_node`, JSON `state`, and canonical `state_hash`. The API validates the state hash before storing a checkpoint. No pickle deserialization is used.
