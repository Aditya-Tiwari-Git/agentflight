# AgentFlight: AI Agent Time-Travel Debugger and Failure Replay System

**Document type:** Product requirements + technical architecture + implementation blueprint + reusable AI coding prompt  
**Status:** Proposed portfolio project, not an implemented product  
**Primary objective:** Demonstrate senior-level AI engineering capabilities through reproducible debugging of stateful, tool-using AI agents.

---

## 1. Executive Summary

**AgentFlight** is an open-source developer platform for recording, inspecting, replaying, branching, and comparing executions of AI agents. Developers can locate a failing step, inspect the exact prompt, model response, retrieved evidence, tool arguments and results, restore a captured checkpoint, substitute a mocked tool response, and compare the original execution against the modified branch.

**One-sentence pitch:** *Time-travel debugging for AI agents: reproduce what happened, change one step, and see what happens next.*

**Portfolio goal:** Demonstrate distributed tracing, stateful orchestration, event sourcing, deterministic mocks, checkpoint recovery, debugging UX, backend design, testing, and deployment. The system should provide real evidence rather than a decorative trace viewer.

**Important limitation:** A recorded replay can be deterministic when all relevant model outputs and external side effects are replayed from captures. A new live LLM call is a fresh execution, not an exact reproduction. AgentFlight must label these modes clearly.

## 2. Problem and Motivation

An AI agent may take 15 or more steps: receive a request, search documents, query an API, retrieve customer data, reason about an invoice or refund, invoke another tool, and produce an incorrect answer or action. Conventional logs show scattered messages but do not reliably answer:

- What was the first observable divergence from the expected execution?
- Which input, retrieved document, tool output, or model response led to the failure?
- Can the exact original behavior be reproduced without live API calls?
- What happens if one tool response is corrected?
- Did the fix resolve the failure without causing a new one?

**Representative failure:** An invoice agent selects the oldest invoice instead of the latest. AgentFlight should let the developer inspect the invoice retrieval, replay the original trace, patch the retrieval response in a branch, continue execution, and compare the two paths.

## 3. Users and Core Jobs

| Persona | Job to be done |
|---|---|
| Agent developer | Debug incorrect reasoning, tool use, and final outputs |
| AI platform engineer | Diagnose intermittent failures and execution regressions |
| Reliability engineer | Reproduce timeout, retry, state, and API failure scenarios |
| Security engineer | Analyze suspicious tool invocations in a safe sandbox |
| Engineering interviewer | Observe a credible end-to-end debugging workflow |

### Primary user journey

1. Connect a LangGraph agent with the AgentFlight Python SDK.
2. Run an instrumented task and capture events, spans, inputs/outputs, and checkpoints.
3. Open the execution timeline and inspect a failing step.
4. Select **Replay original** to reproduce using recorded model/tool responses.
5. Select **Fork at step**, edit an allowed tool response, and create a branch.
6. Resume the branch with explicit replay semantics and safe mocked side effects.
7. Compare the branches: event sequence, state differences, tool calls, outputs, errors, latency, and costs.
8. Mark the first observable divergence and export a reproducible regression fixture.

## 4. Product Scope

### MVP (must work end to end)

- Instrument **one LangGraph agent** with a Python SDK.
- Capture model calls, tool calls, retrieved documents, state transitions, timestamps, and errors.
- Store append-only execution events and checkpoint snapshots in PostgreSQL.
- Render an execution timeline with per-step details.
- Reproduce an original run in **recorded deterministic replay** mode without contacting external model or tool providers.
- Fork at a checkpoint, substitute a tool response, and continue using a clearly defined replay mode.
- Compare original and forked branches with the first observable difference highlighted.
- Export a sanitized replay fixture and run it in CI.
- Run the entire demonstration locally using Docker Compose and synthetic data.

### Phase 2

- Live continuation with new model calls, explicitly marked nondeterministic.
- More complete state diffs, retry visualization, failure clustering, trace search.
- Framework-neutral adapters through OpenTelemetry semantic conventions.
- Optional LangChain and custom Python-agent adapters.
- Run-level cost estimates and performance summaries.
- Failure annotations, comments, and shareable internal reports.

### Out of scope for MVP

- Universal support for every agent framework.
- Guaranteed deterministic replay of arbitrary third-party systems.
- Production execution of refunds, emails, or other irreversible actions.
- Autonomous root-cause claims without evidence.
- Multi-tenant SaaS billing and enterprise SSO.

## 5. Success Criteria and Acceptance Tests

| Capability | Acceptance criterion |
|---|---|
| Capture | A 10–15-step demo run shows ordered events, trace/span IDs, tool inputs/outputs, and checkpoint references |
| Original replay | With network/model/tool access disabled, replay reproduces captured event outputs and final state hashes for deterministic fixtures |
| Branching | Developer can fork from a valid checkpoint and replace exactly one selected tool result |
| Continuation | Branch proceeds according to documented recorded or live continuation semantics; unsafe side effects remain mocked |
| Comparison | UI highlights first divergent event and changed final output, state, and tool sequence |
| Fault injection | A reproducible wrong-invoice scenario can be triggered and repaired |
| CI | A replay fixture fails before the fix and passes after the fix |
| Observability | Every run and branch has correlated run ID, trace ID, parent ID, and timestamps |
| Security | Secrets and PII are redacted; external writes are disabled in replay by default |

Suggested local performance target, not a guarantee: support 100 concurrent stored demo runs and a 15-step trace without UI freezes; measure rather than assume overhead.

## 6. System Architecture

```text
LangGraph Demo Agent
        |
 AgentFlight Python SDK / Instrumentation
        |
   Event + Span Collector  ----> OpenTelemetry traces
        |
 FastAPI Ingestion and Query API
        |
   PostgreSQL Event Store <----> Checkpoint / Artifact Storage
        |
 Replay and Branch Orchestrator ----> Mock Tool/Model Registry
        |                                  |
        +----> Sandboxed Agent Runner <----+
        |
  Diff / Divergence Analyzer
        |
 Next.js Debugging Dashboard
        |
 Timeline | Inspector | Replay Controls | Branch Diff | Export

Redis + worker queue: asynchronous replay jobs and status updates
Docker Compose: local database, Redis, API, worker, frontend, demo services
```

### Component responsibilities

1. **SDK:** Wrap/instrument agent execution; emit structured events; preserve correlation IDs.
2. **Collector:** Validate and ingest ordered event envelopes; handle retries and duplicates.
3. **Event store:** Persist immutable events and references to snapshots/artifacts.
4. **Checkpoint manager:** Capture restorable agent state and execution configuration.
5. **Replay engine:** Serve recorded model/tool outputs in exact order with signature checks.
6. **Branch engine:** Clone checkpoint lineage and apply explicit override records.
7. **Sandbox runner:** Resume agents with mocked external side effects and strict limits.
8. **Diff engine:** Compare normalized event paths, state snapshots, and outcomes.
9. **Dashboard:** Provide timeline, drill-down, replay, branch creation, and comparison.

## 7. Recommended Stack

| Layer | Technology | Rationale |
|---|---|---|
| Core language | Python 3.12+ | Agent integrations and backend tooling |
| Agent orchestration | LangGraph | Stateful graphs and checkpoint integration |
| API | FastAPI + Pydantic | Typed contracts and asynchronous APIs |
| Tracing | OpenTelemetry | Span correlation and extensible instrumentation |
| Persistent store | PostgreSQL | Durable event records, checkpoints, JSONB queries |
| Queue/cache | Redis + Celery or RQ | Asynchronous replay jobs |
| Frontend | Next.js + TypeScript | Interactive debugging UI |
| UI diagrams | React Flow (optional) | Execution graph visualization |
| Deployment | Docker Compose initially | Reproducible local demo |
| Tests | pytest, pytest-asyncio, Playwright | Unit, integration, and UI coverage |
| CI | GitHub Actions | Replay regression fixtures |

Prefer a modular monolith until there is a demonstrated need for multiple deployable services. Pin compatible library versions at implementation time.

## 8. Event Sourcing and Data Model

**Rule:** Store an immutable sequence of events. Derived summaries and materialized views may be rebuilt. Do not overwrite historical events when creating branches.

### Event envelope (illustrative)

```json
{
  "event_id": "evt_001",
  "run_id": "run_original",
  "branch_id": "main",
  "sequence": 8,
  "trace_id": "trace_123",
  "span_id": "span_008",
  "parent_span_id": "span_007",
  "event_type": "tool.result",
  "node_name": "fetch_invoices",
  "timestamp": "2026-01-01T10:00:00Z",
  "tool_name": "get_customer_invoices",
  "input_ref": "artifact_tool_input_8",
  "output_ref": "artifact_tool_output_8",
  "checkpoint_before": "cp_007",
  "checkpoint_after": "cp_008",
  "metadata": {"status": "success", "schema_version": 1}
}
```

This timestamp is illustrative. In real implementations use UTC timestamps plus a monotonic sequence counter, since wall-clock time alone cannot guarantee ordering.

### Minimum database entities

- `projects(id, name, owner_id, created_at)`
- `agents(id, project_id, framework, name)`
- `agent_versions(id, agent_id, code_revision, config_hash, created_at)`
- `runs(id, agent_version_id, trace_id, status, started_at, ended_at, parent_run_id)`
- `branches(id, run_id, parent_branch_id, fork_event_id, fork_checkpoint_id, mode, created_at)`
- `events(id, run_id, branch_id, sequence, event_type, span_id, parent_span_id, payload_ref, timestamp)`
- `checkpoints(id, run_id, branch_id, event_sequence, state_ref, state_hash, serializer_version)`
- `artifacts(id, content_hash, storage_uri, content_type, redaction_status)`
- `overrides(id, branch_id, target_event_id, replacement_artifact_id, created_at)`
- `replay_jobs(id, branch_id, status, error, created_at, completed_at)`
- `diff_reports(id, left_branch_id, right_branch_id, first_divergence, report_ref)`
- `audit_logs(id, actor_id, action, target_id, timestamp)`

**Design decisions:** enforce unique `(run_id, branch_id, sequence)`; use idempotency keys for ingestion; version event schemas; encrypt sensitive artifacts; keep artifact retention configurable. JSONB is acceptable for small payloads; large content should live in artifact storage with hashes and references.

## 9. Replay Semantics: The Hardest Engineering Problem

Clearly implement and label **three different modes**:

### A. Recorded deterministic replay

- Never call live model providers or external tools.
- Return captured responses from a versioned recording registry.
- Verify request fingerprints, tool names, ordering, and checkpoint compatibility.
- Fail clearly on missing or mismatched recordings rather than silently improvising.
- Intended for exact reproduction and regression fixtures.

### B. Branch replay with override

- Restore a checkpoint immediately before a selected step.
- Replace a selected tool result with a developer-supplied, schema-validated artifact.
- Continue using recorded responses **only where the subsequent request fingerprint still matches**.
- On mismatch, stop with a clear divergence/missing-recording status or switch to a separately authorized live continuation mode.
- Record the override and all newly generated events as a child branch; never mutate the original.

### C. Live continuation (later phase)

- Restore a checkpoint and execute new LLM calls with controlled external tool access.
- Capture provider, model, model version if available, parameters, prompt templates, seeds if supported, and tool definitions.
- Treat output as a **new experiment**, not deterministic reproduction.
- Mock or block irreversible external actions unless explicitly authorized in a safe test environment.

### Replay fidelity contract

Record at minimum: graph/code revision, prompt and tool schemas, model/provider settings, full messages or safely redacted replay-safe equivalents, retrieved context, tool outputs, execution state, dependency versions, and external service mock fixtures. A redacted trace may not be sufficient for bit-exact replay; support restricted encrypted raw artifacts when permitted.

## 10. Deterministic Tool and Model Mocking

Define a `ReplayProvider` interface with methods such as:

```python
class ReplayProvider:
    async def model_response(self, request_fingerprint: str): ...
    async def tool_response(self, tool_name: str, request_fingerprint: str): ...
```

Use canonical JSON serialization, normalized tool arguments, stable request fingerprints, and strict schema validation. Record tool response ordering and error/timeout outcomes. Avoid hash-only matching when two identical calls occur at different points; include occurrence index or span context.

### Fault injection examples

- Wrong invoice ordering.
- Missing invoice record.
- Tool returns stale customer data.
- API timeout at step 6.
- Rate limit on the second attempt.
- Duplicate response event.
- Malformed JSON tool output.

## 11. Checkpointing and Branch Lineage

A checkpoint must include graph state, pending node, relevant execution metadata, and versioned serialization details. Restore only with a compatible graph/code version, or report an explicit incompatibility.

Branch lineage example:

```text
Original run: run_100 / main
  step 1 -> 2 -> ... -> 7 -> 8 (wrong invoice) -> 9 -> final wrong answer
                           |
                           +-- branch_fix_invoice
                               restore cp_007
                               override step 8 tool result
                               continue -> new step 9 -> corrected answer
```

Do not claim that replacing a tool response guarantees a corrected result. The branch is an experiment and may expose additional problems.

## 12. Divergence Detection and Comparison

Implement a layered comparison:

1. **Structural:** Event types, node names, tool sequence, parent-child span relationships.
2. **Inputs:** Normalized prompts, tool arguments, retrieval document IDs.
3. **Outputs:** Tool results, model messages, final answer.
4. **State:** Key-level JSON diffs of checkpoint snapshots.
5. **Performance:** Wall time, model tokens, retries, errors, estimated cost.
6. **Assertions:** Did the task meet expected business rules?

**First observable divergence** is the earliest comparable point at which normalized events or state differ. It is not automatically the causal root cause. Surface verified differences separately from AI-generated diagnostic hypotheses.

## 13. Dashboard UX

### Page 1: Runs
- Search/filter by agent, status, time, version, and failure type.
- Open a run and see duration, tool count, errors, and final result.

### Page 2: Execution timeline
- Vertical timeline or directed graph with numbered steps.
- Expand model calls, tool calls, retrieval, checkpoints, errors.
- View sanitized input/output and state before/after.
- Select a step to replay or fork.

### Page 3: Replay controls
- Select replay mode and checkpoint.
- Inspect required recordings and compatibility status.
- Run replay; display progress, warnings, and missing fixtures.

### Page 4: Branch editor
- Select tool result to override.
- Edit JSON in a schema-validated editor.
- Preview side-effect policy and execute sandboxed continuation.

### Page 5: Comparison
- Side-by-side timelines and state diff.
- First divergence marker.
- Changed tool arguments, outputs, final answers, and assertions.
- Export a regression fixture/report.

### Page 6: Settings
- SDK keys, redaction policy, retention, agent versions, replay safety policy.

Accessibility: keyboard navigation, readable status text in addition to color, loading/error/empty states, responsive layout.

## 14. API Contracts (Initial)

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/projects` | Create project |
| POST | `/api/v1/agents` | Register agent |
| POST | `/api/v1/runs` | Start/record run metadata |
| POST | `/api/v1/runs/{run_id}/events` | Batch ingest events |
| GET | `/api/v1/runs` | Paginated runs |
| GET | `/api/v1/runs/{run_id}` | Run metadata |
| GET | `/api/v1/runs/{run_id}/timeline` | Ordered trace events |
| GET | `/api/v1/events/{event_id}` | Detailed event and artifact references |
| POST | `/api/v1/runs/{run_id}/replays` | Start recorded replay |
| POST | `/api/v1/runs/{run_id}/branches` | Create checkpoint fork and override |
| GET | `/api/v1/replay-jobs/{job_id}` | Job status |
| POST | `/api/v1/branches/compare` | Compare branches |
| GET | `/api/v1/diffs/{diff_id}` | Diff report |
| POST | `/api/v1/branches/{branch_id}/export-fixture` | Generate sanitized regression fixture |

Use typed request/response schemas, explicit authorization, pagination, idempotency keys, rate limits, and consistent error codes. Replay and branch creation are asynchronous jobs.

## 15. Sample Agent and Demonstration Scenario

Build a **synthetic customer invoice and refund assistant** with tools:

```python
get_customer(customer_id)
get_customer_invoices(customer_id)
get_invoice_details(invoice_id)
search_refund_policy(query)
check_refund_eligibility(invoice_id)
request_refund_approval(invoice_id, amount)
```

**Synthetic fixture:** Customer `C-104`, invoices `INV-001` (older) and `INV-009` (latest). The user asks: "What is my latest invoice's payment status?"

**Failure:** A deliberately flawed tool fixture returns invoices in an order that the agent mistakenly treats as newest-first; the agent selects `INV-001`.

**Expected behavior:** Compare issue dates and select `INV-009`.

**Demo flow:**
1. Execute the intentionally faulty 10–15-step workflow.
2. Show wrong final invoice and the trace evidence.
3. Replay the original without external API calls and verify identical captured outputs.
4. Fork immediately before invoice retrieval/selection.
5. Override the retrieval response to include unambiguous issue dates and ordering.
6. Continue in the supported mode; if recorded continuation mismatches, explicitly switch to a safe live experiment or supply new recordings.
7. Compare original and branch, highlighting first divergence and corrected invoice.
8. Export the failing case as a CI regression test.
9. Fix invoice-selection logic in code and run the regression fixture against the new version.

**Safety:** No real customer information or actual refund processing.

## 16. Testing Strategy

### Unit tests
- Event serialization and schema migration.
- Event ordering, deduplication, and idempotency.
- Request fingerprint stability.
- Mock lookup and mismatch errors.
- Checkpoint compatibility validation.
- State diff and first-divergence logic.
- Redaction and authorization checks.

### Integration tests
- Instrumented LangGraph agent -> API -> PostgreSQL.
- Original replay with all network access disabled.
- Branch with tool-output override.
- Worker crash and job retry.
- Artifact missing or corrupt.
- Two simultaneous branch replays.

### End-to-end tests
- Run appears in UI.
- Timeline expands correctly.
- Branch creation validates JSON.
- Comparison highlights first divergence.
- Fixture export is downloadable and runnable.

### Failure-injection tests
- Model API timeout; tool timeout; malformed payload; missing checkpoint; incompatible graph revision; interrupted worker; duplicate event; unauthorized external write.

## 17. Security, Privacy, and Operational Guardrails

- Capture only necessary data; redact API keys, auth headers, PII, and secrets.
- Encrypt sensitive artifacts at rest; restrict access by project and role.
- Use signed or authenticated SDK ingestion, short-lived credentials, and audit logs.
- Run replay workers in isolated containers with network egress disabled by default.
- Replace write-capable tools with mocks unless an explicit safe environment allows them.
- Apply resource limits (CPU, memory, execution duration, token budget, event size).
- Treat trace contents as untrusted input; prevent stored XSS and unsafe rendering.
- Maintain retention and deletion policies; document what cannot be replayed after redaction/deletion.
- Never present a replay branch as proof of real-world correctness without independent assertions.

## 18. Eight-Week MVP Roadmap

Assumption: roughly 15–20 focused hours/week. Reduce scope before compromising replay correctness.

| Week | Deliverables | Definition of done |
|---|---|---|
| 1 | Repo, Docker Compose, FastAPI, PostgreSQL, demo LangGraph agent | One agent task runs locally with synthetic data |
| 2 | SDK instrumentation, event schema, ingestion | Ordered tool/model events persist with trace IDs |
| 3 | Checkpoint storage and timeline API | State snapshots linked to events; timeline query works |
| 4 | Next.js timeline inspector | Developer can inspect failing step and artifacts |
| 5 | Recorded deterministic replay engine | Offline replay matches original fixture outputs |
| 6 | Fork + tool-output override + safe continuation | Branch executes without mutating original trace |
| 7 | Diff engine + regression fixture export | First divergence shown; CI fixture runnable |
| 8 | Security hardening, tests, docs, deployment, demo | Reproducible end-to-end demo and public repo |

**Stretch weeks 9–12:** Live continuation, richer graph visualization, additional agent adapters, diagnostic hypotheses, benchmarking, cloud deployment.

## 19. Suggested Repository Structure

```text
agentflight/
├── backend/
│   ├── app/api/
│   ├── app/models/
│   ├── app/schemas/
│   ├── app/services/events/
│   ├── app/services/checkpoints/
│   ├── app/services/replay/
│   ├── app/services/branches/
│   ├── app/services/diff/
│   ├── app/workers/
│   └── migrations/
├── sdk/agentflight/
│   ├── instrumentation/
│   ├── events.py
│   ├── client.py
│   └── replay_provider.py
├── frontend/
│   ├── app/
│   ├── components/timeline/
│   ├── components/inspector/
│   └── components/compare/
├── demo_agents/invoice_assistant/
├── fixtures/invoice_failure/
├── tests/unit/
├── tests/integration/
├── tests/e2e/
├── docs/
│   ├── architecture.md
│   ├── replay-semantics.md
│   ├── event-schema.md
│   ├── security-model.md
│   └── demo-guide.md
├── .github/workflows/
├── docker-compose.yml
├── pyproject.toml
└── README.md
```

## 20. Portfolio and Interview Presentation

**Show, don't just claim:**
- Original failing run with 10–15 events.
- Full trace including prompt, tool arguments, output, and state transition.
- Deterministic offline replay.
- Checkpoint fork and changed tool response.
- Side-by-side branch comparison.
- CI regression that fails before a code fix and passes afterward.
- Architecture, trade-offs, security policy, and replay limitations.

**Interview talking points:** Why event sourcing? Why checkpoint compatibility matters? How do you prevent duplicate side effects? How do you handle nondeterministic LLM calls? How do you define first divergence? What data must be redacted? What are the performance and storage trade-offs?

**Resume description (only after building):**
> Developed AgentFlight, an AI agent debugging platform with OpenTelemetry-based execution tracing, versioned checkpointing, deterministic recorded replay, branch-based tool-response overrides, and state-aware execution diffs using Python, LangGraph, FastAPI, PostgreSQL, Redis, and Next.js.

Add real measured results only after testing (e.g., supported event throughput, replay fidelity on fixtures, or reduction in manual debugging time from a documented experiment).

## 21. Risks and Design Trade-offs

| Risk | Mitigation |
|---|---|
| LLM nondeterminism | Separate recorded replay from live continuation |
| Hidden state or side effects | Capture relevant state; mock all external writes |
| Trace volume and cost | Configurable sampling, compression, artifact references, retention |
| Framework-specific internals | Start with LangGraph; keep normalized event schema independent |
| Sensitive data in prompts | Redaction, encryption, access control, retention policy |
| Incorrect root-cause claims | Report observed divergence separately from hypotheses |
| Version drift | Record graph revision, dependency versions, schema versions |
| Scope creep | Finish deterministic replay + branching before advanced AI diagnosis |

## 22. Useful Technical References

- [LangGraph documentation](https://docs.langchain.com/oss/python/langgraph/overview)
- [OpenTelemetry documentation](https://opentelemetry.io/docs/)
- [FastAPI documentation](https://fastapi.tiangolo.com/)
- [PostgreSQL documentation](https://www.postgresql.org/docs/)
- [Next.js documentation](https://nextjs.org/docs)
- [Docker Compose documentation](https://docs.docker.com/compose/)

These are starting points; verify current versions and APIs during implementation.

---

# 23. COPY-PASTE PROMPT FOR ANY AI CODING ASSISTANT

You are a **principal AI engineer, distributed-systems architect, Python backend engineer, and developer-tools product engineer**. Build the **AgentFlight AI Agent Time-Travel Debugger and Failure Replay System** described in this document.

## Non-negotiable requirements

1. Preserve the product's purpose: capture, inspect, deterministically replay, fork, modify, resume, compare, and export agent executions.
2. Build a **real working vertical slice**, not placeholder classes or a mock-only dashboard.
3. Use Python, LangGraph, FastAPI, OpenTelemetry, PostgreSQL, Redis, Next.js, and Docker, adding dependencies only when justified.
4. Implement append-only execution events, versioned checkpoints, and branch lineage.
5. Define and enforce replay semantics: recorded replay is offline and deterministic for complete fixtures; live continuation is nondeterministic and clearly labeled.
6. Never silently call a live model or external tool when a recording is missing.
7. Never allow replay to execute irreversible side effects by default.
8. Provide schemas, migrations, API contracts, tests, synthetic fixtures, Docker setup, and clear documentation.
9. Explain architectural decisions and identify limitations honestly.
10. Do not fabricate benchmark results or claim that unimplemented features work.

## Start with these deliverables

**Step 1:** Write a concise PRD with user stories and testable acceptance criteria.  
**Step 2:** Design the component architecture, event envelope, PostgreSQL schema, checkpoint format, replay state machine, and REST API contracts.  
**Step 3:** Create the monorepo and runnable Docker Compose environment.  
**Step 4:** Implement the first end-to-end slice: synthetic invoice agent -> SDK trace -> persisted event store -> timeline API -> minimal UI.  
**Step 5:** Implement offline recorded replay, then checkpoint fork with one tool-result override, then a branch diff.  
**Step 6:** Add tests, CI, security controls, documentation, and the interview demonstration.

For every implementation phase, provide: files changed, runnable commands, tests, expected output, actual limitations, and next dependency-ordered tasks. If you cannot execute code, explicitly say which steps remain unverified.

**Definition of success:** A developer can show an agent selecting the wrong invoice, reproduce the original trace offline, fork from the preceding checkpoint, substitute the invoice tool result, continue safely, inspect the first divergence, and export a regression fixture that catches the original bug.
