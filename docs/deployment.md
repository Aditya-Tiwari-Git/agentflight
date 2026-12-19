# Deployment guide

This guide prepares a free synthetic demo deployment using a Cloudflare Pages static export, a Render FastAPI web service, and Neon PostgreSQL. It does not deploy anything. Set up provider accounts and enter secrets in provider dashboards yourself. Verify the providers' current terms and quotas before each deployment; free-tier limits change.

## Supported free demo topology

```mermaid
flowchart LR
  Browser -->|HTTPS static assets| Pages[Cloudflare Pages]
  Browser -->|HTTPS JSON API| Render[Render FastAPI]
  Render -->|TLS PostgreSQL| Neon[Neon PostgreSQL]
  Render -. no live inference .-> Provider[AI provider]
  Render -. durable branch jobs need a worker .-> Worker[Optional worker]
```

Cloudflare serves only static files; the browser calls the API directly. The API is public synthetic-demo mode with live inference disabled and must not receive private traces. The browser build-time `NEXT_PUBLIC_AGENTFLIGHT_API_URL` is public and is not a secret. Use the production Pages origin in the API's CORS allowlist.

## Current free-tier constraints checked 2026-12-19

- **Cloudflare Pages:** the static site path avoids Pages Functions; static asset requests are free/unlimited under the current Pages docs. Free Pages currently allow 500 builds/month, one concurrent build, a 20-minute build timeout, and up to 20,000 files per site. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) and [Pages Functions pricing](https://developers.cloudflare.com/pages/functions/pricing/) describe the separate Functions/Workers quotas. AgentFlight does not need a Pages Function.
- **Render:** Free web services use 512 MB RAM, spin down after 15 minutes without inbound traffic, and may take about a minute to start again. The free workspace allowance is 750 instance hours/month. Free web filesystems are ephemeral. Free Render Postgres is 1 GB, has no backups/managed pooling, and expires 30 days after creation. Free background workers are not offered. See [Render free instances](https://render.com/docs/free).
- **Neon:** the current Free plan lists 100 projects, 100 CU-hours/project/month, 1 GB storage/project, 5 GB egress/project, and up to 10 branches/project. Compute scales to zero after inactivity; hitting compute or egress suspends compute until reset, while storage caps prevent growth. See [Neon pricing and Free plan limits](https://neon.com/pricing).

These limits make this a public portfolio/demo topology, not a production availability or durability promise. Neon is selected instead of Render Postgres because Render's free database expires after 30 days and has no free backup support. Keep independent database exports; verify retention and restore procedures yourself.

## 1. Create Neon database

1. Create a Neon project and database in a region close to the Render service.
2. Copy the pooled connection string from Neon (the hostname commonly contains `-pooler`). Require TLS (`sslmode=require`).
3. In Render, set `AGENTFLIGHT_DATABASE_URL` to a SQLAlchemy-compatible URL:

   ```text
   postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require
   ```

   Preserve Neon’s URL-escaped password and query parameters. Do not commit this value. The API container runs `alembic upgrade head` before Uvicorn starts. Use a single API instance for the free demo; migration-at-startup is not a coordinated multi-replica migration strategy.

4. Create a manual database export and test a restore before storing meaningful data. Free quotas are not a backup plan.

## 2. Create Render API service

1. Connect the repository to Render and choose **New > Blueprint**. Review `render.yaml`; it defines one free Docker web service with health check `/api/v1/health`.
2. Set required manual environment values:
   - `AGENTFLIGHT_DATABASE_URL`: Neon pooled TLS URL above.
   - `AGENTFLIGHT_CORS_ORIGINS`: JSON array containing the exact Pages production origin, e.g. `["https://agentflight-demo.pages.dev"]`.
3. Confirm `AGENTFLIGHT_DEMO_MODE=true` and `AGENTFLIGHT_LIVE_INFERENCE_ENABLED=false`. Do not set provider keys, bootstrap credentials, or live admin tokens on this public demo.
4. Deploy and check the Render health endpoint. Expect cold-start delay after inactivity. Never treat a health check as proof that data retention or backups are configured.

The free Render plan has no always-on background worker. AgentFlight's durable branch/replay jobs require `python -m app.worker` running continuously. In this free topology queued branch jobs will not progress; do not advertise branch replay as available. To enable those workflows, run the worker on a separately supported always-on host or select a paid Render worker. The static fixture explorer remains read-only and explicitly labeled.

## 3. Create Cloudflare Pages frontend

1. Create a Pages project linked to this repository. Keep the repository root as the build root because the frontend imports checked-in fixtures from `fixtures/`.
2. Set build command to:

   ```sh
   cd frontend && npm ci && npm run build
   ```

3. Set build output directory to `frontend/out`. This repo uses Next.js `output: "export"`; do not enable Next.js server functions or a Pages Functions adapter.
4. Add the build environment variable `NEXT_PUBLIC_AGENTFLIGHT_API_URL` with the Render API URL and `/api/v1`, e.g. `https://agentflight-api.onrender.com/api/v1`.
5. Deploy. Add the resulting exact `https://<project>.pages.dev` origin to Render's `AGENTFLIGHT_CORS_ORIGINS`, then redeploy Render. Preview branch domains are intentionally not wildcard-allowed; configure an explicit preview origin only when needed.
6. Test the Pages site, API health, synthetic demo run, CORS preflight, and fixture-browsing behavior. A static site build alone does not verify API reachability.

## Docker quickstart (self-host)

Requirements: Docker Engine/Desktop with Compose v2. The synthetic demo has no AI key requirement.

```sh
git clone <repository-url>
cd agentflight
docker compose up --build
```

Open `http://localhost:3000`, `http://localhost:8000/docs`, and `http://localhost:8000/api/v1/health`. Compose starts PostgreSQL, applies migrations before the API starts, then starts the worker and static frontend. The local Compose database credentials are development defaults, not production credentials. For a detached stack use `docker compose up --build -d`; stop it with `docker compose down`. `docker compose down -v` deletes the local PostgreSQL volume.

The default profile is synthetic-only and does not call a model. To keep live inference disabled, leave `AGENTFLIGHT_LIVE_INFERENCE_ENABLED=false` and the provider key empty. For trusted self-host SDK ingestion, configure a 32+ character bootstrap token and use the private setup in [SDK docs](sdk.md). Do not use public demo mode for private trace uploads.

## Rollback and operations

- Roll back frontend and API code through their provider deployment history, but verify database migration compatibility first. No automatic destructive downgrade is provided.
- Monitor API health, Render instance hours, Neon CU-hours/storage/egress, and Cloudflare build count. Set billing/usage alerts where the service offers them.
- Export Postgres before schema changes and test restoration. Do not rely on free provider instances as a durable system of record.
- This repository has not been deployed to Cloudflare, Render, or Neon. Dashboard setup, CORS, migrations on Neon, and public behavior must be completed and verified by the owner.
