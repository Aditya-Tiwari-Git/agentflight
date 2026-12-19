# ADR 0001: Modular monolith and PostgreSQL-backed jobs

- Status: Accepted
- Date: 2026-12-15

## Context

The product needs a free self-hosted demo with durable events and replay jobs. The implementation contract supersedes the original Redis requirement and disallows mandatory paid services.

## Decision

Use a modular Python monolith with FastAPI and a separate worker process from the same image. PostgreSQL is the durable event store and the future job queue. Redis is optional and not required. The public synthetic demo makes no model calls.

## Consequences

Local setup needs Docker Compose and PostgreSQL. Milestone 1 includes the database schema and persistence of demo runs/events; durable queue claiming and leases are deferred to milestone 4. The UI and replay engine are also later milestones.
