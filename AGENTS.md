# AgentFlight Engineering Instructions

Treat `docs/codex-master-prompt.md` as the implementation contract and `docs/product-spec.md` as the product requirements. Where they conflict, the master prompt governs implementation choices.

## Engineering standards
- Build working product behavior; do not replace core functionality with mock APIs, decorative UI, or fabricated metrics.
- Keep a modular monolith: FastAPI API and separately invokable worker from one backend image, PostgreSQL as durable store/queue, and a static-export-compatible Next.js frontend.
- Pin compatible dependency versions and commit lockfiles. No paid service or AI key is required for the synthetic demo. Keep secrets out of source, fixtures, logs, and browser storage.
- Use Python 3.12+, typed Pydantic contracts, SQLAlchemy, Alembic, explicit service boundaries, and strict TypeScript.
- Events are append-only. Enforce unique `(run_id, branch_id, sequence)`, stable canonical hashes, UTC timestamps plus sequence ordering, schema versions, payload limits, and ingestion idempotency. Never mutate original runs when branching.
- Checkpoints are bounded versioned JSON, never untrusted pickle; store graph revision, serializer version, pending node, state, and required execution metadata.
- Public demo accepts bounded synthetic operations only. Never execute arbitrary submitted code, call live models, arbitrary external URLs, or external writes.

## Replay safety
- Label recorded replay, branch replay, and live continuation distinctly.
- Recorded replay executes the supported graph via captured outputs and strict canonical request fingerprints; it never calls providers or external tools.
- Missing/mismatched recordings, incompatible graph/serializer versions, corrupt artifacts, and fingerprint mismatches fail closed. Never improvise or fall back to live calls.
- A branch restores a compatible checkpoint, applies only its validated selected override, preserves immutable history and lineage, and reuses recordings only when fingerprints match. A mismatch stops explicitly.
- External writes are blocked or mocked. Live continuation, if later implemented, is a separately authorized, budgeted, nondeterministic experiment.
- First divergence is the earliest observed normalized difference, not proof of root cause. An override does not guarantee correctness.

## Security and UI
- Redact secrets/PII before persistence and document replay-fidelity tradeoffs. Scope private data by project; render trace contents as text.
- Enforce request/event/artifact bounds, validation, structured errors, CORS allowlists, and applicable rate limits. Public mode has no private trace upload or anonymous private-run access.
- Every visible control works or is visibly disabled with an explanation. Provide loading/empty/error states, keyboard support, non-color status text, responsive behavior.
- Cold-start fixture browsing is explicitly labeled fixture browsing, never a new replay.

## Testing and milestones
- Run relevant format, lint, type, unit, integration, and browser checks supported by the environment. Test implemented safety guarantees and failure paths.
- Never mark an unrun test passing. Record exact commands and blockers in `docs/implementation-status.md`.
- At each milestone inspect the diff, fix failures, report changed files, commands, limitations, manual actions, and stop at the milestone boundary.
- Do not deploy, purchase services, expose secrets, or push without owner approval. Make no unverified deployment, performance, or fidelity claims.
