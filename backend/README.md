# Backend

The backend is the main application API for the Industry Readiness Platform (IRP). It owns PostgreSQL data, authentication, CV storage, community content, analytics, ingestion, and integrations with the Scraper and Advisor ML services.

FastAPI serves the browser-facing REST API. PostgreSQL stores durable records, Redis supports cache and short-lived state, Celery runs scheduled ingestion, MinIO stores CV PDFs, and gRPC connects the backend to the Scraper and Advisor containers.

Job and market skill filters resolve aliases through the [IRP taxonomy owned by Scraper](../ml-services/Scraper/src/classifier/taxonomy/skills.json). The database and API retain stored display labels. See the [Phase 01 implementation report](../ml-services/Scraper/docs/implementation/PHASE_01_IMPLEMENTATION_REPORT.md) for generation, versioning, and compatibility details.

## Table of contents

- [Responsibilities](#responsibilities)
- [Architecture](#architecture)
- [Runtime startup](#runtime-startup)
- [Ingestion](#ingestion)
- [Analytics](#analytics)
- [Authentication](#authentication)
- [REST API](#rest-api)
- [Advisor integration](#advisor-integration)
- [CV integration](#cv-integration)
- [Community](#community)
- [Admin operations](#admin-operations)
- [Health and readiness](#health-and-readiness)
- [Configuration](#configuration)
- [Running locally](#running-locally)
- [Docker Compose](#docker-compose)
- [Database migrations](#database-migrations)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)

## Responsibilities

The backend is responsible for:

- Serving authenticated and public HTTP APIs.
- Managing user accounts, profiles, and JWT sessions.
- Storing CV metadata and PDF objects.
- Managing community topics and replies.
- Scheduling and controlling job ingestion.
- Storing jobs and daily analytics tables.
- Calling the Scraper to discover and classify jobs.
- Calling the Advisor for chat and CV comparison.
- Exposing read-only market data to the Advisor.
- Serving health, readiness, audit, settings, and administration endpoints.

The backend does not scrape websites or run language models directly. Those responsibilities belong to the Scraper and Advisor services.

## Architecture

```text
Browser / frontend
  |
  | HTTP / WebSocket
  v
FastAPI backend
  +-- API routes
  +-- Pydantic request/response schemas
  +-- SQLAlchemy async services
  +-- JWT authentication
  +-- Redis rate limits and chat history
  +-- MinIO CV storage
  |
  +-- PostgreSQL
  |     +-- users and profiles
  |     +-- CV metadata
  |     +-- jobs and skills
  |     +-- daily analytics
  |     +-- ingest runs
  |     +-- settings and audit records
  |     +-- community
  |
  +-- Celery beat
  |     +-- ingest.tick every minute
  |     +-- ingest.run in a worker
  |
  +-- Scraper gRPC :50051
  |
  +-- Advisor gRPC :50052
  |
  +-- MarketData gRPC :50053
        +-- read-only analytics and jobs for Advisor
```

The backend process also starts a market-data gRPC server. The Advisor calls this server when it needs live job counts, skill demand, trends, or job details.

## Runtime startup

`backend.main:create_app()` creates the FastAPI application and registers exception handlers and all `/api/v1` routers.

On application startup, the lifespan function:

1. Loads typed settings from environment variables and `.env`.
2. Creates the PostgreSQL async engine and session factory.
3. Creates Redis and gRPC clients.
4. Creates the settings and health services.
5. Attempts to seed the configured admin account.
6. Starts the internal `MarketDataService` gRPC server.
7. Runs until shutdown, then closes ML-service channels, Redis, and PostgreSQL.

Admin seeding failures do not stop the API; they are logged because migrations may not have been applied.

The Docker command runs Alembic migrations before starting Uvicorn:

```sh
alembic upgrade head
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

## Ingestion

### Schedule

Celery beat publishes `ingest.tick` every 60 seconds. The tick loads admin-editable settings and decides whether a scrape is due.

The ingest service prevents overlapping runs with a Redis lock named `lock:ingest`, with a 30-minute lock timeout.

Only one beat process should run. Celery workers are allowed to execute ingest tasks and advisor tasks.

### Trigger sources

An ingest run can be:

- Scheduled by beat.
- Triggered through `POST /api/v1/admin/ingest/run`.

The run row is written before the Scraper is called, so a failed scrape has an auditable state.

### Due rules

The `SettingsService` values include:

| Setting | Default | Range |
|---|---:|---|
| `ingest_enabled` | true | boolean |
| `scrape_interval_hours` | 24 | 1-168 |
| `scrape_max_age_days` | 0 | 0-365 |
| `max_jobs` | 1000 | 100-100000 |
| `seen_keys_retention_days` | 180 | 30-3650 |

A run is due when:

- Ingest is enabled.
- No run exists.
- The configured interval has elapsed.
- A failed run has remained failed for at least one hour.
- A run marked `running` is older than one hour and can be treated as abandoned.

### Scraper call

The backend sends `seen_job_keys` to the Scraper so that stored job descriptions are not fetched again.

The Scraper client:

- Uses the standard gRPC health service.
- Sets a 16 MB send/receive message limit.
- Retries `UNAVAILABLE` and `DEADLINE_EXCEEDED` up to three times.
- Uses exponential backoff.
- Rejects an incomplete stream that has no summary event.

The default scrape timeout is 900 seconds.

### Transaction behavior

Job storage and analytics updates occur in one database transaction.

For each new job:

1. Normalize a cluster slug.
2. Insert or update the job.
3. Insert canonical skills.
4. Insert a seen-key record.
5. Increment the daily cluster count.
6. Increment daily skill counts.

Jobs in cluster `other` are stored but excluded from cluster and skill analytics.

The count date is based on:

- `posted_at`, if supplied.
- Otherwise the collected-at/scraped-at time.
- The date is clamped to not be in the future.

### Run status

| Status | Meaning |
|---|---|
| `success` | Scraper completed with no source errors |
| `partial` | Some sources failed but at least one source returned jobs |
| `failed` | Scraper was unavailable or every source failed |

A partial or successful ingest updates the latest `as_of` date used by analytics.

Pruning removes:

- The oldest jobs beyond `max_jobs`.
- Seen keys older than `seen_keys_retention_days`.

Pruning does not remove daily analytics history.

## Analytics

Analytics reads only daily count tables. It does not scan every retained job.

Supported windows:

- `24h`
- `30d`
- `6m`
- `1y`

The backend calculates:

- Postings per cluster.
- Cluster share percentages.
- Most demanded skills.
- Monthly demand trend counts.

The API fills missing months in trend responses with zero. The Advisor contract therefore receives a complete monthly series.

### Cluster name mapping

PostgreSQL stores scraper slugs:

```text
software_engineering
devops_cloud
cybersecurity
networking_infrastructure
data_ai
other
```

Browser and Advisor endpoints use names such as:

```text
Software Engineering
DevOps/Cloud
Cybersecurity
Networking & Infrastructure
Data & AI
```

Cluster input is accepted in several forms, including:

- Database slug.
- Scraper label.
- Advisor/API name.

## Authentication

### Passwords

Passwords are Argon2-hashed. Login responses use a generic invalid-credentials message to avoid revealing whether an email exists.

### Access and refresh tokens

JWT settings are:

- `HS256` by default.
- Access token: 15 minutes by default.
- Refresh token: 14 days by default.

Refresh tokens are rotated:

1. Decode the presented refresh token.
2. Reject it if its JTI is in Redis.
3. Verify the user still exists and is active.
4. Add the old JTI to the Redis deny set.
5. Issue a new access/refresh pair.

Logout adds the refresh-token JTI to the deny set. The short-lived access token remains valid until expiration.

Every access-token request loads the user from PostgreSQL, so account deletion or deactivation takes effect immediately.

### Default admin

On startup, the backend attempts to seed:

- `ADMIN_EMAIL`
- `ADMIN_PASSWORD`

It does not overwrite an existing account if the password or email environment variable changes later.

### Swagger login

Swagger's OAuth2 form posts to `/api/v1/auth/token`. Open **Authorize** and enter the user's email as the username and the account password.

## REST API

The API is rooted at `/api/v1`.

OpenAPI documentation is available at:

```text
http://localhost:8000/docs
http://localhost:8000/redoc
http://localhost:8000/openapi.json
```

### Health

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Liveness |
| GET | `/api/v1/health/ready` | Dependency readiness |

### Authentication

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/v1/auth/register` | Create a student account with optional study details and career preference |
| POST | `/api/v1/auth/login` | JSON login |
| POST | `/api/v1/auth/token` | Swagger form login |
| POST | `/api/v1/auth/refresh` | Rotate refresh token |
| POST | `/api/v1/auth/logout` | Revoke refresh token |

### Users and profiles

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/me` | Current user |
| GET | `/api/v1/me/profile` | Academic affiliation and career profile |
| PUT | `/api/v1/me/profile` | Replace profile and sync it to Advisor |
| DELETE | `/api/v1/me` | Delete account and private Advisor data |

Profiles contain:

- University selection, external university name when applicable, and Vavuniya faculty.
- Current semester.
- Target cluster.
- Self-assessed skills.
- Goals.
- Constraints.

Memory consent is currently false in profiles sent to Advisor. Consent storage is not part of the current backend implementation.

The backend derives the supported programme identifier and curriculum version from the saved university and faculty. Users can save a career preference regardless of academic affiliation.

### CVs

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/me/cvs` | List owned CV metadata |
| POST | `/api/v1/me/cvs` | Upload a PDF |
| GET | `/api/v1/me/cvs/{cv_id}/download` | Download the owned PDF |
| DELETE | `/api/v1/me/cvs/{cv_id}` | Delete the PDF and metadata |

Limits:

- Maximum 3 CVs per student.
- Maximum 5 MB per PDF.
- PDF header and `.pdf` extension are validated.
- Selectable text is extracted for comparison.

CV storage is MinIO/S3-compatible. Objects are cleaned up if database or upload operations fail.

### Jobs

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/jobs` | Search or list jobs |
| GET | `/api/v1/jobs/{key}` | Get one job |

Job search supports:

- Free-text query.
- Cluster.
- Comma-separated canonical skills; all requested skills must match.
- Location.
- Maximum posting age.
- Limit and offset.

The public response includes the latest successful or partial ingest `as_of` timestamp.

### Analytics

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/analytics/cluster-demand` | Postings and shares by cluster |
| GET | `/api/v1/analytics/top-skills` | Top skills by all or one cluster |
| GET | `/api/v1/analytics/demand-trend` | Monthly cluster or skill counts |

### Advisor chat

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/v1/advisor/ask` | HTTP SSE relay |
| WebSocket | `/api/v1/advisor/chat` | Streaming browser chat |
| POST | `/api/v1/advisor/compare-cv` | Compare a CV with a posting |

The backend stores only the last six chat turns for a user/session in Redis. Chat history expires after two hours.

The SSE route sets `X-Session-Id` so the client can reuse a session.

WebSocket first-frame format:

```json
{
  "token": "<access token>",
  "question": "What should I learn next?",
  "session_id": "optional-session-id"
}
```

The WebSocket emits:

```json
{"event":"session","data":{"id":"session-id"}}
```

and then relays Advisor events as:

```json
{"event":"token","data":{"text":"..."}}
```

Closing the WebSocket cancels the Advisor gRPC call.

### Community

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/community/topics` | Public topic list |
| GET | `/api/v1/community/topics/{id}` | Public topic and replies |
| POST | `/api/v1/community/topics` | Create topic |
| POST | `/api/v1/community/topics/{id}/replies` | Add reply |

Community categories are separate from job clusters:

- Software Engineering
- DevOps/Cloud
- Cybersecurity
- Networking
- Data/AI
- Systems/Low-Level

Topics and replies use camelCase JSON and millisecond timestamps. Author display names are generated anonymously or are `Deleted user` after account deletion.

## Advisor integration

The backend's `AdvisorClient` sends the service secret on every call.

The metadata used for admin calls includes:

```text
x-service-secret: <ADVISOR_SERVICE_SECRET>
x-admin-key: <ADVISOR_ADMIN_KEY>
```

The browser never receives the Advisor admin key.

### Student calls

- `Ask`: streams advice events with the authenticated account's current profile.
- `CompareCv`: returns structured CV feedback.
- `UpsertUserProfile`: pushes a profile to Advisor.
- `DeleteUser`: deletes Advisor profile and memory state.

The backend sets `user_id`, profile context, and conversation scope from the authenticated account.

### Profile synchronization

After a profile update:

1. PostgreSQL saves the profile.
2. The backend pushes it to Advisor.
3. If Advisor is unavailable, the profile remains saved.
4. The backend retries synchronization on the next chat.

### Account deletion

Account deletion:

1. Deletes the user account.
2. Removes CV PDFs and metadata.
3. Removes private Advisor state.
4. Keeps community posts and replies.
5. Replaces author display with `Deleted user`.

Advisor deletion uses a Celery task with retries if the Advisor is unavailable.

## CV integration

CV comparison accepts:

- `job_key`.
- Either `cv_id`, an owned uploaded CV, or pasted `cv_text`.

The backend:

1. Loads the stored job and verifies it has a description.
2. Loads optional career context.
3. Extracts PDF text or uses pasted text.
4. Rolls back the database read transaction before waiting on the model.
5. Calls Advisor with at most 16,000 description characters and 24,000 CV characters.

If PDF text extraction fails, the API asks the client to paste the CV instead.

## Community

Community routes enforce Redis fixed-window limits:

| Operation | Default limit |
|---|---|
| Topic creation | 5 per user per hour |
| Replies | 10 per user per 5 minutes |
| Public topic reads | 300 per IP per minute |
| Public searches | 120 per IP per minute |

Search and read limits are trust-based. `TRUSTED_PROXIES` defines which frontend proxies may supply `X-Forwarded-For`.

If no trusted proxy is configured, direct request IPs are used. Behind an unconfigured frontend proxy, all users may appear to share the proxy IP.

## Admin operations

Admins can manage:

- System settings.
- Ingest runs.
- Advisor status and provider model configuration.
- Provider probes.
- Knowledge reindexing.
- Advisor usage.
- Community moderation.
- Audit logs.

Important routes include:

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/admin/settings` | Read settings and schemas |
| PUT | `/api/v1/admin/settings` | Update settings |
| POST | `/api/v1/admin/ingest/run` | Queue immediate ingest |
| GET | `/api/v1/admin/ingest/runs` | Ingest history |
| GET | `/api/v1/admin/advisor/status` | Advisor status |
| GET | `/api/v1/admin/advisor/model` | Provider and tier configuration |
| PUT | `/api/v1/admin/advisor/model` | Update model configuration |
| GET | `/api/v1/admin/advisor/providers` | Provider inventory |
| POST | `/api/v1/admin/advisor/probe` | Probe providers |
| POST | `/api/v1/admin/advisor/reindex` | Rebuild knowledge index |
| GET | `/api/v1/admin/advisor/usage` | Usage report |
| DELETE | `/api/v1/admin/community/topics/{id}` | Delete topic |
| DELETE | `/api/v1/admin/community/replies/{id}` | Delete reply |
| GET | `/api/v1/admin/audit` | Search audit records |

Setting changes and moderation actions are recorded in audit logs.

## Health and readiness

Liveness only reports that the FastAPI process is running.

Readiness checks:

- PostgreSQL `SELECT 1`.
- Redis `PING`.
- Scraper gRPC standard health status.
- Advisor `GetStatus`.

Health results are cached for 10 seconds by default.

Readiness returns 503 only when PostgreSQL or Redis is down. Scraper or Advisor failures are reported as dependency status values but do not mark the whole backend unavailable.

## Configuration

Settings are loaded with Pydantic Settings from environment variables and a local `.env`.

### Storage

| Variable | Default |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/readiness` |
| `REDIS_URL` | `redis://localhost:6379/0` |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` |
| `MINIO_ENDPOINT` | `localhost:9000` |
| `MINIO_ACCESS_KEY` | `readiness` |
| `MINIO_SECRET_KEY` | development password |
| `MINIO_BUCKET` | `readiness-cvs` |
| `MINIO_SECURE` | false |

### ML services

| Variable | Default |
|---|---|
| `SCRAPER_URL` | `localhost:50051` |
| `ADVISOR_URL` | `localhost:50052` |
| `MARKET_GRPC_BIND` | `127.0.0.1:50053` |
| `ADVISOR_SERVICE_SECRET` | development secret |
| `ADVISOR_ADMIN_KEY` | development admin secret |

Inside Docker, use container names such as `scraper:50051`, `advisor:50052`, and `backend:50053`.

### Authentication

| Variable | Default |
|---|---|
| `JWT_SECRET` | development secret |
| `JWT_ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_MINUTES` | 15 |
| `REFRESH_TOKEN_DAYS` | 14 |
| `ADMIN_EMAIL` | `admin@example.com` |
| `ADMIN_PASSWORD` | `change-me` |

Production validation rejects development secret values and requires a JWT secret of at least 32 characters.

### HTTP and limits

| Variable | Default |
|---|---|
| `ENV` | `dev` |
| `CORS_ORIGINS` | localhost ports 3000 and 5173 |
| `TRUSTED_PROXIES` | empty |
| `ADVISOR_ASKS_PER_MINUTE` | 10 |
| `LOGIN_PER_MINUTE_IP` | 20 |
| `LOGIN_PER_MINUTE_EMAIL` | 10 |
| `REGISTER_PER_HOUR_IP` | 10 |
| `SCRAPE_TIMEOUT_SECONDS` | 900 |
| `HEALTH_CACHE_SECONDS` | 10 |
| `HEALTH_TIMEOUT_SECONDS` | 2 |

Community limits can also be configured through settings:

- Topic creation.
- Replies.
- Read requests.
- Searches.

Set `PROGRAM_ID` to the exact `program.id` in the Advisor curriculum.

Never commit populated `.env` or `secrets.txt` files.

## Running locally

Requirements:

- Python 3.12.
- PostgreSQL.
- Redis.
- MinIO.
- `uv`.

Copy the environment template:

```powershell
cd backend
Copy-Item .env.example .env
uv sync
```

Start PostgreSQL and Redis:

```powershell
docker compose up postgres redis minio -d
```

Apply migrations:

```powershell
uv run alembic upgrade head
```

Run the API:

```powershell
uv run python -m backend
```

Or run Uvicorn directly:

```powershell
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Run the Celery worker and beat separately:

```powershell
uv run celery -A workers.celery_app worker --loglevel=INFO
```

```powershell
uv run celery -A workers.celery_app beat --loglevel=INFO
```

Run exactly one beat process. Multiple beat processes can duplicate scheduled work.

Open:

```text
http://127.0.0.1:8000/docs
```

## Docker Compose

The repository-level Compose stack is the recommended deployment.

From the repository root:

```powershell
Copy-Item secrets.txt.example secrets.txt
# Fill the secrets file
docker compose --env-file secrets.txt up --build -d
```

The backend Compose project starts:

- PostgreSQL.
- Redis.
- MinIO.
- Backend API.
- Celery worker.
- Celery beat.
- Prometheus and Grafana for backend, Scraper, and Advisor HTTP metrics.

ML services are optional for API startup but required for ingestion and Advisor features.
Set a unique `GRAFANA_ADMIN_PASSWORD` in `secrets.txt` before starting the stack. Prometheus
and Grafana are bound to localhost; open Prometheus at `http://localhost:9090` and Grafana at
`http://localhost:3001`. Grafana provisions a Prometheus datasource and IRP Services, Backend API,
and ML Services dashboards.
The application metrics endpoints expose HTTP request counts and latency at `/metrics`; they do
not expose Advisor's admin-only usage metrics.

Published backend ports:

| Service | Host binding |
|---|---|
| REST | `127.0.0.1:8000` |
| Market gRPC | `127.0.0.1:50053` |
| PostgreSQL | `127.0.0.1:5432` |
| Redis | `127.0.0.1:6379` |
| MinIO | `127.0.0.1:9000` |

Stop services:

```powershell
docker compose down
```

Remove persisted database/object-storage volumes:

```powershell
docker compose down -v
```

## Database migrations

Alembic configuration is at `alembic.ini`.

Create a migration after changing ORM models:

```powershell
cd backend
uv run alembic revision --autogenerate -m "describe the change"
```

Review the generated migration before applying it.

Apply migrations:

```powershell
uv run alembic upgrade head
```

Check the current revision:

```powershell
uv run alembic current
```

The migrations are written for PostgreSQL.

## Testing

Run tests from `backend/`:

```powershell
uv sync
uv run pytest
```

Tests use in-memory SQLite and fake Scraper/Advisor implementations by default. The test configuration ignores local `.env` values.

To run PostgreSQL-specific tests:

```powershell
$env:TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/readiness_test"
uv run pytest
```

The test suite covers:

- Authentication and token rotation.
- User and profile operations.
- CV validation and storage behavior.
- Jobs and analytics.
- Scraper and Advisor gRPC clients.
- Ingest scheduling and transactions.
- Community reads, writes, limits, and moderation.
- Health and readiness.
- Admin settings and audit operations.

## Project layout

```text
backend/
├── Dockerfile
├── README.md
├── pyproject.toml
├── uv.lock
├── .env.example
├── alembic.ini
├── alembic/
├── scripts/
│   └── generate_proto.py
├── src/
│   ├── api/
│   │   ├── deps.py
│   │   └── v1/
│   │       ├── router.py
│   │       └── endpoints/
│   ├── backend/
│   │   ├── main.py
│   │   └── __main__.py
│   ├── core/
│   │   ├── config.py
│   │   ├── clusters.py
│   │   ├── security.py
│   │   ├── ratelimit.py
│   │   └── exceptions.py
│   ├── db/
│   │   ├── session.py
│   │   └── redis.py
│   ├── models/
│   ├── schemas/
│   ├── services/
│   │   ├── ingest_service.py
│   │   ├── analytics_service.py
│   │   ├── cv_service.py
│   │   └── grpc/
│   ├── workers/
│   │   ├── celery_app.py
│   │   ├── runtime.py
│   │   └── tasks/
│   └── proto/
└── tests/
```

Generated gRPC modules live under `src/proto/`. Regenerate them after changing protobuf contracts:

```powershell
uv run python scripts\generate_proto.py
```

## Troubleshooting

### API startup succeeds but ingestion fails

- Check PostgreSQL migrations.
- Verify `SCRAPER_URL` or Docker service name.
- Confirm the Scraper is on the private network.
- Inspect `/api/v1/admin/ingest/runs`.

### Advisor chat returns unavailable

- Verify `ADVISOR_URL`.
- Confirm `ADVISOR_SERVICE_SECRET` matches the Advisor `SERVICE_SECRET`.
- Check Advisor logs and `/api/v1/admin/advisor/status`.

### Market tools return 401 or unavailable

- Verify `ADVISOR_SERVICE_SECRET` matches both backend and Advisor.
- Confirm the backend market gRPC server is listening on `MARKET_GRPC_BIND`.
- From Docker, use `0.0.0.0:50053`.

### CV upload fails

- Confirm the request content type is `application/pdf`.
- Send an URL-encoded PDF filename in `X-CV-Filename`.
- Check the 5 MB and 3-CV limits.
- Verify MinIO credentials and bucket availability.

### Community read limits are shared unexpectedly

Set `TRUSTED_PROXIES` to the exact frontend proxy IP or CIDR and ensure it sets or appends `X-Forwarded-For`.

Do not trust arbitrary proxy ranges because direct callers could spoof the header.

### Production startup rejects secrets

Set `ENV=production` and replace:

- `ADVISOR_SERVICE_SECRET`
- `ADVISOR_ADMIN_KEY`
- `JWT_SECRET`
- `ADMIN_PASSWORD`
- `MINIO_SECRET_KEY`

Do not use development values, and ensure `JWT_SECRET` is at least 32 characters.
