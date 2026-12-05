# Backend (Industry Readiness Platform)

FastAPI + PostgreSQL + Redis + Celery. gRPC to the scraper and the advisor. Full design: `BACKEND_PLAN.md`.

## Status

Milestones 1 to 6 are built; milestone 7 (hardening) is partly done (see "Before you deploy").

| Area | What works |
|---|---|
| Health | `GET /api/v1/health` (liveness), `GET /api/v1/health/ready` (postgres, redis, scraper via `grpc.health.v1`, advisor via `GetStatus`; cached 10 s; 503 only when postgres or redis is down) |
| Ingest | Celery beat fires `ingest.tick` every minute; a run starts when due (interval and on/off are admin settings). One run at a time (Redis lock), `known_keys` from `seen_job_keys`, retries, partial runs, job cap pruning, daily count tables |
| Analytics and jobs | Public read endpoints for cluster demand, top skills, demand trends, job listings, and job details. Advisor reads the same data through the internal `MarketDataService` gRPC service. |
| Auth and profile | register, login, `/auth/token` (Swagger Authorize), refresh rotation, logout, `/me`, `/me/profile`, `DELETE /me` (also deletes in the advisor, with a Celery retry) |
| Advisor chat | `WS /api/v1/advisor/chat` for browser chat. Send `{token, question, session_id}` as the first JSON frame. The backend streams Advisor gRPC events as `{event, data}`. Closing the socket cancels generation. The existing HTTP SSE endpoint remains available. |
| CV comparison | Authenticated `POST /api/v1/advisor/compare-cv` accepts a `job_key` and either an owned `cv_id` or pasted `cv_text`. The backend resolves the posting and optional career profile and calls Advisor over gRPC. |
| Community | `GET /community/topics` and `/community/topics/{id}` are public; creating a topic or reply needs a login. JSON is camelCase with millisecond timestamps (unlike the rest of the API). Authors show as `users.display_name` (random `member-xxxxxxxx`), or "Deleted user": posts stay when an account is deleted. Its six categories are separate from the job clusters (`src/core/community.py`). Admins remove posts with `DELETE /admin/community/topics/{id}` and `/admin/community/replies/{id}` (audited) |
| Admin | settings (scrape interval, job cap, ...), ingest runs and "run now", advisor model/provider/usage/probe/reindex proxy, audit log |

Cluster names: the database stores the scraper slug (`devops_cloud`); the API speaks the advisor names (`DevOps/Cloud`, `Data & AI`) and accepts all three spellings. One mapping in `src/core/clusters.py`.

## Run the tests

```
uv sync
uv run pytest        # 184 tests (1 needs PostgreSQL and is skipped on SQLite), in-memory SQLite + fake gRPC scraper/advisor, ignores your .env
```

Set `TEST_DATABASE_URL=postgresql+asyncpg://...` to run them on PostgreSQL.

## Run it

Whole stack, from the repo root (the folder holding `compose.yaml`, `backend/` and `ml-services/`):

```powershell
copy secrets.txt.example secrets.txt     # fill in the values
docker compose --env-file secrets.txt up --build -d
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

## Setup notes

- One `secrets.txt` at the repo root. `SERVICE_SECRET` and `ADMIN_KEY` are required and are shared by the backend and the advisor.
- Leave `BACKEND_GRPC_TARGET` unset in Compose to use `backend:50053`. For a host-run Advisor, use `localhost:50053`.
- Scraper test API is on host port 8002; the backend is on 8000.
- `PROGRAM_ID` must equal `program.id` in the advisor's `curriculum.yaml`.
- The scraper's gRPC port 50051 has no auth. It is published on 127.0.0.1 only; remove the mapping if you do not run the backend on the host.

## Before you deploy

- If the frontend server proxies API calls, put its address (IP or CIDR) in `TRUSTED_PROXIES`, and check that it sets or appends `X-Forwarded-For`. Otherwise all visitors behind it share one Community read limit (300/min) and search limit (120/min). Trust only that proxy, not a range that direct callers can come from. Uvicorn itself already believes the header from `127.0.0.1`.
- Set `ENV=production`: the app then refuses default secrets and a JWT secret under 32 characters.
- Real secrets (not `secrets.txt` in the repo), HTTPS in front, TLS or a private network for gRPC.
- Not built (by decision, plan section 1): chat history in the database, memory facts, consent storage, export endpoint. Profiles are sent with `consent.store_memory = false` until consent exists.

## Layout

`src/api` routes and dependencies, `src/services` business logic and gRPC clients, `src/models` ORM, `src/schemas` DTOs, `src/workers` Celery, `src/proto` gRPC stubs (regenerate with `uv run python scripts/generate_proto.py` after changing a `.proto`), `alembic/` migrations (written for PostgreSQL).
