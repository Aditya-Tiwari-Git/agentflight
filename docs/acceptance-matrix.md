# Milestone 1 acceptance matrix

| Requirement | Evidence in this milestone | Verification |
|---|---|---|
| Synthetic no-key invoice agent | LangGraph workflow uses fixed C-104 and invoice fixtures; wrong selector chooses oldest item | Unit test source in `tests/unit/test_demo_agent.py` |
| Ordered 10–15 event trace | Stream each graph node update, add run/checkpoint events, sequence and trace/span IDs | Capture test expects 11 ordered events |
| Durable append-only event store and checkpoint snapshots | PostgreSQL run/branch/event/checkpoint models, transaction persistence, unique sequence constraint, and database trigger preventing event update/delete | API integration test source; runtime blocked in current environment |
| Typed API and bounded public demo | Pydantic accepts only synthetic customer C-104 and the fixed demo question; run-list limit is capped and errors are structured | API integration test source; execution blocked |
| Reproducible local services | Compose PostgreSQL, API migration/start, same-image worker entry point | Docker unavailable here |
| No provider keys or external side effects | Demo graph has no network/model/write tools | Source inspection; no runtime network-isolation test in milestone 1 |

Replay and branch behavior are covered in Milestones 3 and 4 below. UI workflows remain later work; SDK ingestion is covered in Milestone 2.

## Milestone 2 acceptance matrix

| Requirement | Evidence in this milestone | Verification |
|---|---|---|
| Python SDK and real LangGraph capture | `sdk/agentflight` tracer/client; synthetic graph captured from actual LangGraph node updates | Unit suite passes with 8 tests, including a real SDK graph capture |
| OpenTelemetry correlation | OTel run/node spans provide trace/span/parent IDs in envelopes; trace ID is stored with the run and span/parent IDs with event rows | Unit trace assertions passed; DB integration assertion is present but could not run to completion |
| Redaction and canonical event data | JSON-only normalizer, common-key/string redaction, timezone validation, canonical payload SHA-256, payload/batch size limits | Unit hash/redaction/non-JSON tests passed |
| Idempotent append-only ingestion | Event ID plus sequence and envelope metadata/hash checks; run row lock; unique sequence constraint and PostgreSQL mutation trigger | Integration tests cover exact retry, conflict, and mutation rejection; blocked by database authentication |
| Checkpoints and query APIs | Validated JSON snapshots, graph revision, serializer version, pending node, state hash; paginated run/timeline/checkpoint plus event/run detail APIs | Real graph capture test passed; PostgreSQL query integration remains blocked |
| Durable synthetic seed fixture | `fixtures/invoice_failure/initial-run.json`, generated from the actual graph | Seed output contained 11 events and selected `INV-001`; fixture readback succeeded |

Local PostgreSQL integration execution did not verify these persistence claims: the listener rejected the configured `agentflight` role password. The acceptance evidence in the database column is therefore test source, not a passing test result.

## Milestone 4 acceptance matrix

| Requirement | Evidence | Verification |
|---|---|---|
| Immutable checkpoint fork and one schema-validated override | Child branch stores parent/fork lineage; original checkpoint/events remain untouched; invoice-list override is bounded and typed | Synthetic branch test preserves original `INV-001` path and produces child `INV-009` path; malformed/duplicate override tests reject |
| Compatible downstream recordings and strict mismatch stop | Branch records corrected `invoice.status(INV-009)` on a fresh synthetic graph execution; stale original `INV-001` status cannot match | Branch tests verify corrected pending result and separate fingerprint mismatch exception |
| Durable PostgreSQL replay queue | `replay_jobs` stores payload/status/result/attempts/lease; worker uses `SKIP LOCKED`, expiration recovery, retries; override table rejects mutation | Queue lease/retry unit tests pass; PostgreSQL endpoint persistence test is present but blocked here by database password authentication |
| First observable divergence and state/output diff | Compare endpoint reports earliest normalized node/output difference after fork plus recursive state/output paths and hashes | Synthetic branch test finds `get_invoices`, verifies state/output differences |
| Sanitized regression fixture export | Versioned branch fixture endpoint redacts before returning source/branch events, recordings, override, and expected state hash | PostgreSQL-backed API integration test source; DB blocked in this environment |
| Buggy/fixed regression | Actual LangGraph with first selector fails expected `INV-009`; latest-date selector on revised graph passes | `python -m app.regression` output: buggy `INV-001`/false; fixed `INV-009`/true; regression gate true |
