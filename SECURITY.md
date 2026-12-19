# Security policy

Please report suspected vulnerabilities privately to the repository maintainers before public disclosure. Include reproduction steps and affected versions; do not include real customer trace contents or secrets in reports.

The public demo is synthetic-only and must not be used to upload private traces. In the default demo profile, generic SDK registration and ingestion are disabled and live inference is rejected even if a provider key is present.

## Self-host credentials

Set `AGENTFLIGHT_DEMO_MODE=false` and configure a random `AGENTFLIGHT_BOOTSTRAP_TOKEN` with at least 32 characters before creating projects. Project creation returns a random project bearer credential once; only its SHA-256 digest is stored. The SDK keeps the credential in process memory. Every private API request requires that project credential, and run, event, branch, checkpoint, comparison, and job reads are scoped to its project. Rotate by creating a replacement project and moving the data under a controlled migration; no credential listing endpoint exists.

Do not expose the bootstrap token, project credentials, live admin token, or provider key in source control, fixtures, browser code, URLs, or logs. Compose passes provider credentials only to the API container. The optional live adapter requires all three of self-host mode, explicit `AGENTFLIGHT_LIVE_INFERENCE_ENABLED=true`, and a configured server-side `AGENTFLIGHT_OPENAI_API_KEY`; its admin token must be at least 32 random characters. It uses a fixed provider URL, refuses redirects, limits prompt/response sizes and timeouts, and returns generic errors that omit provider responses and headers.

The owner must call `POST /api/v1/admin/live-sessions` with the admin bearer credential to issue a short-lived project-scoped session. The returned session token is ephemeral, stored only as a digest in process memory, has a bounded token budget and request rate, and expires within one hour. A process restart revokes sessions. Live continuation supports only the built-in final invoice answer node; it cannot submit tools, arbitrary URLs, prompts, graph code, or external writes. Provider completion and output token usage are explicitly nondeterministic and persisted only after redaction.

The API bounds request bodies, applies a process-local sliding-window request limit, validates fixed synthetic schemas, and uses an allowlisted CORS policy. Rate state is not shared across replicas; place a proxy or shared limiter in front of multi-replica deployments. The only replay graph is trusted application code using recorded providers that have no live fallback. No submitted Python or pickle is evaluated. Replay is not an OS-isolated sandbox; use a restricted container/network policy for hostile multi-user deployments. Redaction reduces replay fidelity; review the stored result before enabling capture on sensitive workloads.
