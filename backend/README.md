# Backend (Industry Readiness Platform)

FastAPI + PostgreSQL + Redis + Celery. gRPC to the scraper and the advisor. Full design: `BACKEND_PLAN.md`.

## Status

Milestones 1 to 6 are built; milestone 7 (hardening) is partly done (see "Before you deploy").

| Area | What works |
|---|---|
| Health | `GET /api/v1/health` (liveness), `GET /api/v1/health/ready` (postgres, redis, scraper via `grpc.health.v1`, advisor via `GetStatus`; cached 10 s; 503 only when postgres or redis is down) |
| Ingest | Celery beat fires `ingest.tick` every minute; a run starts when due (interval and on/off are admin settings). One run at a time (Redis lock), `known_keys` from `seen_job_keys`, retries, partial runs, job cap pruning, daily count tables |
| Analytics and jobs | `/analytics/cluster-demand`, `/top-skills`, `/demand-trend`, `/jobs`, `/jobs/{key}`. One route for students (Bearer token) and the advisor (`X-Service-Secret`). Responses are checked against `AdvisorService/contracts/backend_tools.openapi.yaml` in the tests |
| Auth and profile | register, login, `/auth/token` (Swagger Authorize), refresh rotation, logout, `/me`, `/me/profile`, `DELETE /me` (also deletes in the advisor, with a Celery retry) |
| Advisor chat | `POST /advisor/ask` (SSE relay, last 6 turns in Redis for 2 h, cancels the gRPC call when the browser leaves, per-user rate limit) |
| Admin | settings (scrape interval, job cap, ...), ingest runs and "run now", advisor model/provider/usage/probe/reindex proxy, audit log |

Cluster names: the database stores the scraper slug (`devops_cloud`); the API speaks the advisor names (`DevOps/Cloud`, `Data & AI`) and accepts all three spellings. One mapping in `src/core/clusters.py`.

## Run the tests

```
uv sync
uv run pytest        # 138 tests, in-memory SQLite + fake gRPC scraper/advisor, no Docker needed
```

Set `TEST_DATABASE_URL=postgresql+asyncpg://...` to run them on PostgreSQL.

## Run it

Whole stack (from the repo root, next to `ml-services/`):

```
cp secrets.txt.example secrets.txt     # fill in the values
docker compose --env-file secrets.txt up --build
```

Open `http://localhost:8000/docs`, log in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` (seeded on first start) via the Authorize button.

Backend only, for development:

```
cp .env.example .env
docker compose up postgres redis -d
uv run alembic upgrade head
uv run python -m backend
uv run celery -A workers.celery_app worker --loglevel=INFO     # and, in another shell:
uv run celery -A workers.celery_app beat --loglevel=INFO       # exactly one beat
```

## Things to do once

1. **Scraper health check.** Apply `ml-services-patches/scraper-grpc-health.patch` to your `ml-services` (adds `grpc.health.v1` to the scraper), then run `uv lock` in `Scraper/`. Without it the scraper shows as down in `/health/ready`.
2. **Advisor to backend URL.** In `secrets.txt` set `BACKEND_BASE_URL=http://backend:8000` (the advisor's default points at the host).
3. **Port clash.** Keep `REST_PORT=8002` in `secrets.txt` (scraper test API vs backend on 8000).
4. **Program id.** `PROGRAM_ID` must equal `program.id` in the advisor's `curriculum.yaml` (still the template value `EXAMPLE-PROGRAM`).
5. The scraper's gRPC port 50051 is published to the host in `ml-services/compose.yaml` and has no auth. Remove that mapping unless you need it.

## Before you deploy

- Set `ENV=production`: the app then refuses default secrets and a JWT secret under 32 characters.
- Real secrets (not `secrets.txt` in the repo), HTTPS in front, TLS or a private network for gRPC.
- Not built (by decision, plan section 1): chat history in the database, memory facts, consent storage, export endpoint. Profiles are sent with `consent.store_memory = false` until consent exists.

## Layout

`src/api` routes and dependencies, `src/services` business logic and gRPC clients, `src/models` ORM, `src/schemas` DTOs, `src/workers` Celery, `src/proto` gRPC stubs (regenerate with `uv run python scripts/generate_proto.py` after changing a `.proto`), `alembic/` migrations (written for PostgreSQL).
