# Release checklist

## Code and build

- [ ] Review the full diff and confirm secrets, real traces, and generated credentials are absent.
- [ ] Run backend lint, unit/integration tests, frontend lint/typecheck/build, Playwright, and Compose config/build; record commands and actual outcomes.
- [ ] Confirm migration head from an empty database and from the previous release; rehearse backup and restore.
- [ ] Confirm fixture export and replay regression tests work offline, with no provider key or network dependency.
- [ ] Check accessibility: keyboard flow, focus order, labels, contrast, responsive layout, reduced motion, and text status beyond color.
- [ ] Review API auth, project isolation, CORS, rate limits, request bounds, secret handling, and public synthetic-only behavior.
- [ ] Run `scripts/benchmark_api.py` against an explicitly disposable database; report measured values only with environment and command.

## Docs and distribution

- [ ] Confirm Docker quickstart from a clean clone with no AI key configured.
- [ ] Confirm SDK install and examples use current API/auth requirements.
- [ ] Verify deployment docs and provider free-tier restrictions against official docs on release day.
- [ ] Review architecture, replay semantics, security model, limits, license, changelog, contribution instructions, and support contact.
- [ ] Reproduce the recruiter demo from a clean database and verify every screenshot/demo claim.

## Deployment (only after owner setup)

- [ ] Configure Cloudflare Pages environment and static output; verify served origin and build URL.
- [ ] Configure Render secrets and health check; keep public mode and live inference restrictions enabled.
- [ ] Configure Neon TLS URL, storage/compute alerts, export/restore process, and retention.
- [ ] Verify production CORS preflight, health, synthetic run persistence, public live-inference denial, and fixture outage behavior.
- [ ] Decide how a continuously running worker will be hosted before enabling queued branch/replay workflows.
- [ ] Verify rollback compatibility, domain/TLS, usage limits, logs, and incident contact.
- [ ] Record deployment URL, commit SHA, time, checks, and remaining limitations only after direct verification.

## Sign-off

- [ ] No unverified deployment, uptime, performance, security, or replay-fidelity claims.
- [ ] Owner approves publishing the release and any external service changes.
