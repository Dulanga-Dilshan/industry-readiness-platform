# Scraper

The Scraper is an asynchronous Python data-ingestion service for the Industry Readiness Platform (IRP). It discovers IT job postings, classifies newly discovered jobs into career clusters, extracts canonical skills, optionally resolves company logos, and streams results to the backend over gRPC.

The backend is the owner of stored job data. Scraper does not own a database: it receives the backend's known job keys, identifies new postings, and sends classification results back to the backend.

## Table of contents

- [Responsibilities](#responsibilities)
- [Architecture](#architecture)
- [Runtime flow](#runtime-flow)
- [Supported sources](#supported-sources)
- [Classification](#classification)
- [Interfaces](#interfaces)
- [gRPC API](#grpc-api)
- [REST test API](#rest-test-api)
- [Company logos](#company-logos)
- [Configuration](#configuration)
- [Running locally](#running-locally)
- [Docker Compose](#docker-compose)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)

## Responsibilities

Scraper is responsible for:

- Scraping configured job sources concurrently.
- De-duplicating jobs across and within sources.
- Filtering LinkedIn postings by age.
- Avoiding description re-fetches for jobs already known to the backend.
- Classifying jobs into five IT career clusters or `other`.
- Extracting canonical, explainable skill names.
- Resolving company logos for newly discovered postings.
- Reporting source-level counts and errors.
- Streaming each result to the backend and finishing with a summary event.

It does not:

- Store or update the database.
- Schedule itself; the backend is expected to call it once per 24-hour cycle.
- Use machine learning for classification. The current implementation uses weighted rules.
- Expose write operations to the public REST test API.

## Architecture

```text
Backend
  |
  | gRPC ScrapeLatest
  | known_keys
  v
Scraper
  +-- ScraperServicer
  +-- scrape_latest()
  |     +-- source scrapers
  |     |     +-- ITPro
  |     |     +-- LinkedIn
  |     |     +-- Rooster
  |     |     +-- Rootcode
  |     +-- logo lookup for new jobs
  |     +-- rule-based classifier for new jobs
  |     +-- newest-first merge
  v
gRPC stream
  +-- job events
  +-- final summary event
```

Dependency direction:

```text
grpc_server -> scraper
grpc_server -> classifier
scraper -> shared Job model
classifier -> rules and skill definitions
```

The scraper and classifier packages do not know about gRPC.

## Runtime flow

Phase 02 adds an optional job-index read after external collection. It supplies advisory key/title matches while preserving the existing known-key optimization and persistence rules. The reverse call is off by default. See the [implementation report](docs/implementation/PHASE_02_IMPLEMENTATION_REPORT.md) and [backend handover](docs/implementation/PHASE_02_BACKEND_HANDOVER.md) for activation and limitations.

### 1. Receive a scrape request

The gRPC request can contain:

- `sources`: source names to run; an empty list means all defaults.
- `known_keys`: keys already stored by the backend in `source:id` format.
- `limit`: maximum number of newest jobs to return.
- `max_age_days`: LinkedIn-specific age override.

The REST test API exposes the same options.

### 2. Merge source options

Default 24-hour options are:

```python
{
    "linkedin": {"max_age_days": 3},
    "itpro": {"all_pages": False},
}
```

Runtime `options` or `max_age_days` values override these defaults. The default LinkedIn age limit is changed to three days for normal backend runs, but a direct LinkedIn scraper call defaults to 365 days.

### 3. Run sources concurrently

`scrape_all()` starts one task per selected source. A source-level exception is isolated: the source is listed in `errors`, and the remaining sources continue.

Unknown source names raise `ValueError` and become an invalid gRPC argument or HTTP 400.

### 4. Merge and sort jobs

Jobs are de-duplicated by `source:source_id`.

If a job is present in more than one category or source search, the first copy is retained for that key. ITPro duplicates across categories are de-duplicated, LinkedIn results are de-duplicated across keywords, and the final merge also de-duplicates across sources.

The final list is newest first. Jobs with no posting date sort last.

### 5. Skip stored descriptions

For ITPro and LinkedIn, a description request is skipped when the source ID appears in `known_keys`.

The service marks these jobs with `is_new=false`, leaves the description empty for the ITPro/LinkedIn code path, and does not classify or resolve a logo for them.

Rooster and Rootcode already include descriptions in their listing payloads and accept `known_ids` only for a uniform scraper interface. Their descriptions are not fetched separately.

### 6. Resolve logos and classify new jobs

Only jobs absent from `known_keys` receive:

- A company-logo lookup when `ENABLE_LOGOS=1`.
- Rule-based classification.
- Canonical skill extraction.

The logo cache is process-local and prevents repeated lookups for the same company within a Scraper process.

### 7. Stream results

The gRPC stream emits one `ScrapeEvent` per job, newest first. The final event is always a `ScrapeSummary`.

The summary includes:

- `total`: number of merged jobs.
- `new_jobs`: number absent from `known_keys`.
- `counts`: jobs returned per source.
- `errors`: source name to error text.

## Supported sources

### ITPro

Name: `itpro`

ITPro uses category pages on `https://itpro.lk/jobs/`.

Configured categories:

- Software Engineering
- Quality Assurance
- Web Development
- Mobile Development
- DevOps/Cloud
- AI and Data
- Hardware and Networking

Behavior:

- One task per category runs concurrently.
- By default, only the first page of each category is read.
- `all_pages=true` follows pagination until an empty/repeated page or `max_pages` is reached.
- `max_pages` defaults to 50.
- Job cards are de-duplicated before descriptions are fetched.
- Description text is read from the `#job-description` section.
- Stored job IDs skip detail requests.

Options:

```python
{
    "categories": ["devops-cloud", "ai-and-data"],
    "all_pages": True,
    "max_pages": 5,
    "top_n": 40,
    "known_ids": ["15030"],
}
```

### LinkedIn

Name: `linkedin`

LinkedIn uses public guest search and job-detail endpoints.

Behavior:

- Searches the configured IT keywords concurrently.
- Defaults to Sri Lanka.
- Filters internship and entry-level experience.
- Searches newest-first order.
- Uses LinkedIn's `f_TPR` filter for limits of 30 days or less.
- Applies a local date cutoff for longer age limits.
- Stops each keyword when it reaches an empty page or `max_pages_per_keyword`.
- Stops adding search results once the shared `target_jobs` limit is reached.
- Fetches descriptions only for non-known IDs.
- Retries HTTP 429, 500, 502, 503, 504, and 999 responses.

Defaults:

| Option | Default |
|---|---|
| `location` | Sri Lanka |
| `max_age_days` | 365 for direct scraper calls |
| `target_jobs` | 800 |
| `max_pages_per_keyword` | 10 |
| `experience_levels` | `1,2` |
| `sort_by` | `DD` |

Normal backend 24-hour runs override `linkedin.max_age_days` to 3 through `LATEST_OPTIONS`.

### Rooster

Name: `rooster`

Rooster uses the JSON API at `https://api.rooster.jobs/jobSearch/jobs/search`.

Behavior:

- Defaults to internship listings in Sri Lanka.
- Requests every available result page.
- Filters to ICT class `Information & Communication Technology`.
- Reads title, company, location, description, and creation date from the API.
- Leaves `link` empty unless `LINK_TEMPLATE` is configured.
- Accepts `known_ids` for interface uniformity but does not use it to skip content because the description is already in the API response.

The API returns a naive `created_at` value. Scraper assumes naive timestamps are UTC.

### Rootcode

Name: `rootcode`

Rootcode reads its careers JSON API at `https://rootcode.ai/api/jobs`.

Behavior:

- Requests the Rootcode company listing.
- Generates a careers-page slug from the position name and job ID.
- Converts listing HTML in the description field to plain text.
- Leaves `posted_at` unset until `DATE_FIELD` is configured.
- Accepts `known_ids` for interface uniformity but does not need to skip a detail request.

## Classification

The [versioned IRP taxonomy](src/classifier/taxonomy/skills.json) supplies exact aliases and cluster weights. Run `python scripts/export_taxonomy.py --check` in this service directory to check generated consumers across the checkout. See the [Phase 01 implementation report](docs/implementation/PHASE_01_IMPLEMENTATION_REPORT.md) for the release and the [job processing specification](docs/implementation/JOB_PROCESSING_SPECIFICATION.md) for the planned ingestion changes.

Classification is a deterministic, explainable baseline under `src/classifier/`.

The classifier:

1. Adds 5 points to a cluster for a matching job-title pattern.
2. Searches title and description for curated skill aliases.
3. Adds the skill's configured cluster weights.
4. Chooses the highest-scoring cluster.
5. Returns `other` if the highest score is below 2.

Confidence is a heuristic, not a probability:

```text
(best_score / all_cluster_scores) * min(1, best_score / 6)
```

### Career clusters

| API cluster | Label |
|---|---|
| `software_engineering` | Software Engineering |
| `devops_cloud` | DevOps / Cloud Engineering |
| `cybersecurity` | Cybersecurity |
| `networking_infrastructure` | Networking & Infrastructure |
| `data_ai` | Data & AI Engineering |
| `other` | Other |

Canonical skills include languages, frameworks, testing tools, DevOps tools, cloud platforms, security tools, networking technologies, databases, and data/AI technologies.

Matching is case-insensitive and whole-token aware. It avoids false matches such as `java` inside `javascript`, while preserving names such as `C++`, `C#`, `.NET`, and `SQL`.

Reclassification is available through `ClassifierService.Classify`, allowing stored jobs to be classified again after rules or skill patterns change.

## Interfaces

The process can expose:

- gRPC on port `50051` by default.
- REST test API on port `9000` by default for direct runs.
- REST test API on container port `8000` in the Docker Compose configuration.
- gRPC standard health-check service.

The REST API is for manual testing and is not a production write API.

## gRPC API

The protobuf contract is `src/grpc_server/proto/jobs.proto`, package `scraper.v1`.

### ScraperService.ScrapeLatest

Request:

```protobuf
message ScrapeLatestRequest {
  repeated string sources = 1;
  repeated string known_keys = 2;
  int32 limit = 3;
  int32 max_age_days = 4;
}
```

Response stream:

- `ScrapeEvent.job`: one classified or known job.
- `ScrapeEvent.summary`: final totals and source errors.

Example Python client:

```python
import grpc
from grpc_server.proto import jobs_pb2
from grpc_server.proto import jobs_pb2_grpc

async with grpc.aio.insecure_channel("localhost:50051") as channel:
    stub = jobs_pb2_grpc.ScraperServiceStub(channel)
    request = jobs_pb2.ScrapeLatestRequest(
        sources=[],
        known_keys=["itpro:15030", "linkedin:4447346769"],
        limit=100,
        max_age_days=3,
    )
    async for event in stub.ScrapeLatest(request):
        which = event.WhichOneof("event")
        if which == "job":
            print(event.job.key, event.job.title, event.job.cluster)
        else:
            print(event.summary)
```

For an unknown source name, the handler aborts with `INVALID_ARGUMENT`.

### ClassifierService.Classify

Request items contain:

- `key`
- `title`
- `description`

The response contains the same key, cluster, confidence, and canonical skills.

Example:

```protobuf
message ClassifyItem {
  string key = 1;
  string title = 2;
  string description = 3;
}
```

The REST `/scraper/classify` endpoint calls the same `classify_items()` service used by gRPC.

### Job fields

| Field | Meaning |
|---|---|
| `key` | Unique key: `source:source_id` |
| `source` | `itpro`, `linkedin`, `rooster`, or `rootcode` |
| `source_id` | Source's original ID |
| `title` | Job title |
| `company` | Employer name |
| `location` | Location text |
| `link` | Application or job-page URL |
| `description` | Description for new jobs or source payloads |
| `posted_at` | UTC timestamp when available |
| `scraped_at` | UTC scrape timestamp |
| `is_new` | True only when absent from `known_keys` |
| `cluster` | Cluster key; empty for known jobs |
| `confidence` | Rule-based heuristic |
| `skills` | Canonical extracted skill names |
| `company_logo_url` | Logo URL for new jobs when found |

### Health check

The standard gRPC health package is enabled for:

- Empty service name
- `scraper.v1.ScraperService`
- `scraper.v1.ClassifierService`

All registered services report `SERVING`.

## REST test API

FastAPI is enabled by default. Direct-run documentation is at:

```text
http://127.0.0.1:9000/docs
```

Docker Compose overrides `REST_PORT=8000`, and the host is published on `127.0.0.1:8002` by default.

### Routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/scraper/health` | Basic process health |
| POST | `/scraper/scrape-latest` | Run real scraping and classification |
| POST | `/scraper/classify` | Classify text without scraping |

OpenAPI is available from FastAPI's `/docs`, `/redoc`, and `/openapi.json` routes.

### Scrape example

```json
{
  "sources": ["itpro"],
  "known_keys": ["itpro:15030"],
  "limit": 20,
  "max_age_days": 3
}
```

Response shape:

```json
{
  "summary": {
    "total": 20,
    "new_jobs": 19,
    "counts": {
      "itpro": 20
    },
    "errors": {}
  },
  "jobs": []
}
```

### Classification example

```json
{
  "items": [
    {
      "key": "example:1",
      "title": "DevOps Engineer",
      "description": "AWS, Docker, Kubernetes, Terraform, CI/CD"
    }
  ]
}
```

## Company logos

The logo pipeline runs only for new jobs and is enabled by default.

For each distinct company name:

1. Remove legal suffixes and normalize the name.
2. Search Wikidata for an official website.
3. If found, prefer a valid LogoHunter image, otherwise use Google's favicon URL.
4. Otherwise run DuckDuckGo searches for a matching official domain.
5. Accept only domains that plausibly match the company name.
6. As a final fallback, inspect the company's LinkedIn page for a LinkedIn logo or official domain.

The logo value is:

- A valid image URL from LogoHunter or LinkedIn.
- A Google favicon URL.
- Empty when no logo is resolved.

Logo failures are isolated. One failed company lookup does not stop scraping or classification.

Set `ENABLE_LOGOS=0` to disable all logo network requests.

## Configuration

Server settings are read from environment variables by `src/grpc_server/config.py`.

| Variable | Default | Description |
|---|---|---|
| `GRPC_HOST` | `0.0.0.0` | gRPC bind address |
| `GRPC_PORT` | `50051` | gRPC port |
| `MAX_MESSAGE_MB` | `16` | gRPC send/receive message limit |
| `ENABLE_REST` | `1` | Enable/disable the REST test API |
| `REST_HOST` | `127.0.0.1` | Direct-run REST bind address |
| `REST_PORT` | `9000` | Direct-run REST port |
| `ENABLE_LOGOS` | `1` | Enable company-logo lookup |

Scraper defaults are in `src/scraper/config.py`:

- Default sources: `itpro`, `linkedin`, `rooster`, `rootcode`
- LinkedIn normal-run age: 3 days
- ITPro normal-run mode: first page only

Source-specific limits are declared in each scraper module. They can be overridden through gRPC or REST request options.

## Running locally

Requirements:

- Python 3.10 or newer.
- `uv`.

Setup:

```powershell
cd ml-services\Scraper
uv sync
uv run python scripts\generate_proto.py
```

Run the server:

```powershell
uv run python -m grpc_server
```

Direct-run defaults:

- gRPC: `127.0.0.1:50051`
- REST: `127.0.0.1:9000`

To change ports in PowerShell:

```powershell
$env:GRPC_PORT="50055"
$env:REST_PORT="9001"
uv run python -m grpc_server
```

To disable REST:

```powershell
$env:ENABLE_REST="0"
uv run python -m grpc_server
```

Open the REST API while running:

```text
http://127.0.0.1:9000/docs
```

Generate protobuf bindings after changing `jobs.proto`:

```powershell
uv run python scripts\generate_proto.py
```

## Docker Compose

From `ml-services/`:

```powershell
docker compose up -d --build scraper
docker compose ps
docker compose logs -f scraper
```

The Compose service publishes:

| Container | Local host binding |
|---|---|
| gRPC `50051` | `127.0.0.1:50051` |
| REST `8000` | `127.0.0.1:8002` |

Key Compose environment values:

```text
GRPC_PORT=50051
ENABLE_REST=1
REST_HOST=0.0.0.0
REST_PORT=8000
```

Set `ENABLE_REST=0` to turn off the test API.

Stop:

```powershell
docker compose stop scraper
```

Remove the Scraper container:

```powershell
docker compose rm -f -v scraper
```

## Testing

Run all tests from `ml-services/Scraper`:

```powershell
uv run pytest
```

The tests cover:

- Rule-based classification.
- Canonical skill matching.
- Logo lookup and domain matching.
- Scraper orchestration and source failures.
- Known-key description behavior.
- gRPC streaming and protobuf conversion.
- REST test endpoints.

The test suite uses fake or mocked network responses where possible and does not require a live external scrape for normal unit testing.

Run one test file:

```powershell
uv run pytest tests\test_grpc_roundtrip.py -v
```

## Project layout

```text
ml-services/Scraper/
├── Dockerfile
├── README.md
├── pyproject.toml
├── uv.lock
├── scripts/
│   └── generate_proto.py
├── src/
│   ├── classifier/
│   │   ├── classifier.py
│   │   ├── clusters.py
│   │   ├── rules.py
│   │   └── skills.py
│   ├── scraper/
│   │   ├── models.py
│   │   ├── service.py
│   │   ├── sorting.py
│   │   ├── config.py
│   │   ├── logos.py
│   │   ├── logo_pipeline.py
│   │   └── scrapers/
│   │       ├── itpro.py
│   │       ├── linkedin.py
│   │       ├── rooster.py
│   │       └── rootcode.py
│   └── grpc_server/
│       ├── __main__.py
│       ├── server.py
│       ├── servicers.py
│       ├── rest_api.py
│       ├── converters.py
│       ├── config.py
│       ├── proto/
│       │   └── jobs.proto
│       └── services/
│           └── job_service.py
└── tests/
```

## Troubleshooting

### A source returns zero jobs

- Check the Scraper process logs.
- Inspect the final `ScrapeSummary.errors` map.
- Verify that the remote site changed its HTML or API.
- Test one source through:

```json
{"sources": ["itpro"]}
```

### A source is reported in the summary without an error

The source can return an empty list successfully. Inspect the server terminal for parser or request messages. ITPro may also stop on an empty or repeated page.

### LinkedIn finds fewer jobs

LinkedIn public guest endpoints can rate-limit or block requests. The scraper retries configured transient statuses and applies an exponential retry delay. Reduce `target_jobs`, add keyword limits, or wait before retrying.

### The REST API cannot be reached

- Direct runs use port `9000` by default.
- Docker Compose publishes container port `8000` as host port `8002`.
- Set `ENABLE_REST=1`.
- Verify `REST_HOST=0.0.0.0` in Docker.

### gRPC is unreachable

- Direct runs use `50051`.
- Docker Compose publishes `127.0.0.1:50051`.
- Check `GRPC_PORT`.
- Verify the Docker healthcheck or process logs.

### Protobuf classes are outdated

After changing `jobs.proto`, regenerate:

```powershell
uv run python scripts\generate_proto.py
```

Then rebuild copied backend stubs or update the backend contract as needed.
