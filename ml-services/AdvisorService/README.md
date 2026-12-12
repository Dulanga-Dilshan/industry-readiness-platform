# AdvisorService

AdvisorService is the AI career-advisor container for the Industry Readiness Platform (IRP). It provides both gRPC and REST/SSE APIs, combines approved knowledge with curriculum and live market data, and routes requests across local and hosted language-model providers.

This service is read-only with respect to market data: it calls the platform backend for analytics and job information, but it does not scrape, mutate, or replace backend records. Student profiles are cached locally under the backend's control and can be deleted through this service.

## Table of contents

- [Responsibilities](#responsibilities)
- [Architecture](#architecture)
- [Question pipeline](#question-pipeline)
- [Interfaces](#interfaces)
- [REST API](#rest-api)
- [gRPC API](#grpc-api)
- [Tools](#tools)
- [Knowledge and curriculum](#knowledge-and-curriculum)
- [Memory and privacy](#memory-and-privacy)
- [Model routing and providers](#model-routing-and-providers)
- [Runtime configuration](#runtime-configuration)
- [Persistence](#persistence)
- [Security](#security)
- [Configuration](#configuration)
- [Running locally](#running-locally)
- [Docker Compose](#docker-compose)
- [Testing and evaluation](#testing-and-evaluation)
- [Troubleshooting](#troubleshooting)
- [Project layout](#project-layout)

## Responsibilities

AdvisorService is responsible for:

- Screening and normalizing student questions.
- Detecting intent and difficulty.
- Choosing the appropriate model tier.
- Gathering approved knowledge, curriculum, personal, and market information.
- Producing and streaming an answer.
- Verifying numbers, citation markers, and secret leakage.
- Comparing a CV with a job description.
- Extracting durable user facts and summaries.
- Persisting runtime configuration, model usage, profiles, caches, and memory.
- Exposing health, provider, quota, usage, evaluation, and administration operations.

## Architecture

```text
Backend / IRP client
  |  REST/SSE or gRPC
  v
AdvisorService
  +-- Input guard and spell correction
  +-- Rule-based triage
  +-- Personal-data eligibility
  +-- Tool/evidence gathering
  |     +-- KnowledgeIndex (Qdrant or memory)
  |     +-- CurriculumTools
  |     +-- Backend market-data tools
  |     +-- Wikipedia / Tavily web tools
  |     +-- User-memory search
  +-- Optional advice agent
  +-- Streaming writer agent
  +-- Rule and optional LLM verification
  +-- Provider router and usage ledger
  |
  +-- SQLite: profiles, ledger, tool cache, runtime config

Backend market service
  +-- REST or internal gRPC at BACKEND_GRPC_TARGET
```

The gRPC server listens on port `50052` by default and the REST/SSE server on port `8001`. A single `AdvisorApp` instance owns all components and is shared by both transports.

Startup behavior:

1. Environment settings are loaded and validated.
2. `SERVICE_SECRET` and `ADMIN_KEY` must be set and must differ.
3. Providers, embeddings, vector storage, knowledge index, curriculum, backend client, memory stores, caches, and tools are initialized.
4. gRPC starts immediately.
5. REST starts if `ENABLE_REST=true`.
6. Knowledge indexing starts asynchronously, so startup is not blocked. Queries are unavailable until the index reaches `ready`.

## Question pipeline

`Ask` requests pass through `advisor/orchestrator.py` in this order:

### 1. Rate and input screening

- `max_input_chars` defaults to `2000`.
- Empty and overlong questions are rejected.
- Prompt-injection and secret-request patterns are refused.
- A per-user sliding limit defaults to 20 requests per 10 minutes.
- A global limit defaults to 2000 requests per day.

### 2. Normalization and spelling

The question is normalized and passed through the configured glossary-based spell corrector. If a correction is made, the stream emits a `corrected` event before continuing.

### 3. Triage

Triage is normally rule-based. It identifies:

| Field | Values |
|---|---|
| Intent | `data`, `knowledge`, `curriculum`, `advice`, `chitchat`, `out_of_scope`, `unclear` |
| Difficulty | `easy`, `medium`, `hard` |
| Career cluster | Software Engineering, DevOps/Cloud, Cybersecurity, Networking & Infrastructure, or Data & AI |
| Window | `24h`, `30d`, `6m`, `1y` |
| Semester | A value such as `3.1` |
| Data wants | `demand`, `top_skills`, `trend`, `jobs` |

An LLM triage agent is used only when rule-based detection is uncertain or a spelling rewrite is needed. Triage also decides which runtime budget and tier to use.

### 4. Fast responses

The service can answer without an LLM:

- Chitchat returns a greeting.
- Off-topic career requests return an out-of-scope response.
- When the profile matches the supported programme, curriculum guidance can ask for a missing semester and career advice can ask for a missing cluster. Other users receive general guidance without a semester prompt.

### 5. Semantic cache

The semantic answer cache is used only for knowledge questions when it is enabled in runtime configuration. It is disabled by default.

The cache key includes:

- Knowledge content hash
- Prompt-file versions
- Model tier
- Retrieval-policy version and curriculum eligibility

Cache entries are kept in memory for at most 500 entries and use embedding cosine similarity. Only stand-alone knowledge answers with sufficient internal evidence can enter the shared cache. Personalized answers, follow-ups, explicit web searches, and current-information requests bypass it.

### 6. Evidence gathering

Evidence is gathered according to intent:

- **Knowledge:** hybrid search over approved documents, followed by a sufficiency check. Straightforward definitions can pass a deterministic check. Uncertain evidence receives a short model check when the budget permits. Missing, weak, unrelated, insufficient, or unavailable knowledge evidence triggers web search.
- **Curriculum:** deterministic curriculum progress and market skill-gap tools.
- **Advice:** curriculum progress, skill gaps, and the relevant learning-path knowledge.
- **Data:** deterministic market tools or an LLM-selected sequence of market tools.

The evidence builder wraps retrieved text in delimited, untrusted-content blocks. It labels knowledge, web, market, and curriculum evidence separately from profile context. Explicit web requests and current technical questions also use web search. When verification is unavailable, the writer can explain established technical concepts and state what it could not verify.

### 7. Advice planning

Hard advice questions can use a dedicated advice agent. Its plan is passed internally to the final writer and is not a substitute for evidence.

### 8. Writer

The writer receives:

- Versioned system and writer prompts.
- Recent conversation history.
- Student context.
- Eligible profile facts and memory hits.
- Retrieved evidence blocks.
- Optional advice-plan notes.
- Runtime output-format instructions.

Writer output is streamed as `token` events. Provider failures can reroute to another provider and, for streamed answers, may emit `reset` before replaying from a new provider.

### 9. Verification

The answer is checked by deterministic rules for:

- Secret values and common API-key formats.
- Numbers not supported by evidence or the question.
- Citation markers that do not point to a returned source.
- Invalid provider or tool behavior.

If a rewrite is required, the service sends the checker's instruction to the writer once. If the rewrite still leaks secrets or unsupported numbers, it returns a safe fallback. Hard questions also receive an optional LLM verifier pass.

If evidence is unavailable or stale, visible `note` events explain the limitation. The answer should not quote unavailable market numbers as current facts.

## Interfaces

The service exposes:

- REST/SSE at `/advisor/*`
- gRPC package `advisor.v1`, service `AdvisorService`
- The internal read-only gRPC market-data service `MarketDataService`

## REST API

All REST routes use FastAPI and are rooted at `/advisor`.

### Authentication headers

| Header | Required for |
|---|---|
| `X-Service-Secret` | Every non-public route |
| `X-Admin-Key` | `/admin/*` and `/eval/*` operations |

Public REST route:

- `GET /advisor/health`

Health response:

```json
{
  "ok": true,
  "index": "building"
}
```

### Ask

`POST /advisor/ask`

```json
{
  "question": "What should I learn for a DevOps career?",
  "user_id": "student-123",
  "session_id": "session-456",
  "turns": [
    {"role": "user", "content": "I am in semester 3.1"},
    {"role": "assistant", "content": "Do you have a target cluster?"}
  ],
  "tier_override": "",
  "remember": true
}
```

- `tier_override` may be `small`, `large`, `local-fast`, or `local-reason`.
- `remember=false` disables memory extraction for that request.
- `turns` is trimmed to the configured history limit, default 6.
- The response is `text/event-stream`.

Example SSE:

```text
data: {"type":"status","data":{"text":"Reading your question"}}

data: {"type":"tool","data":{"name":"get_curriculum_progress","status":"ok"}}

data: {"type":"token","data":{"text":"Start with "}}

data: {"type":"source","data":{"id":"S1","kind":"knowledge","title":"Learning path","ref":"..."}}

data: {"type":"done","data":{"trace_id":"...","intent":"advice","llm_calls":3}}
```

Public SSE event types are `status`, `corrected`, `rerouting`, `reset`, `token`, `source`, `tool`, `note`, `done`, and `error`. Internal usage, tool-call, model, and thinking events are not sent to clients.

### Profile

`PUT /advisor/profile`

Stores or replaces the cached profile. The backend owns the source-of-truth profile and pushes updates to this service.

```json
{
  "user_id": "student-123",
  "institution_id": "vavuniya",
  "program_id": "UOV-BICT-HONS",
  "curriculum_version": "2020/2021",
  "current_semester": "3.1",
  "target_cluster": "DevOps/Cloud",
  "self_assessed_skills": ["Git", "Linux"],
  "goals": ["Become a cloud engineer"],
  "constraints": ["Can study 5 hours per week"],
  "facts": [],
  "summaries": [],
  "consent": {"store_memory": true}
}
```

The profile is cached in `/data/profiles.sqlite` and facts/summaries are synchronized to the vector store.

### Delete user

`DELETE /advisor/user/{user_id}`

Deletes the profile, indexed memories, and per-user rate-limit state.

### Extract memories

`POST /advisor/memories/extract`

Takes conversation turns and returns durable facts and an optional summary:

```json
{
  "user_id": "student-123",
  "session_id": "session-456",
  "remember": true,
  "turns": [
    {"role": "user", "content": "My goal is to become a cybersecurity analyst"},
    {"role": "assistant", "content": "What type of experience do you have?"}
  ]
}
```

The backend may persist `merged_facts` and then push the updated profile back through `PUT /advisor/profile`.

### Status

`GET /advisor/status`

Returns index state, chunk count, embedding model, curriculum status, and enabled providers.

### Admin routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/advisor/admin/config` | Snapshot runtime configuration and providers |
| PUT | `/advisor/admin/config` | Merge runtime configuration |
| PUT | `/advisor/admin/model` | Change a tier order or provider setting |
| GET | `/advisor/admin/providers` | Provider inventory and Ollama model status |
| POST | `/advisor/admin/probe` | Probe streaming/tool support |
| POST | `/advisor/admin/reindex` | Force knowledge-index rebuild |
| GET | `/advisor/admin/usage` | Usage and reroute report |
| GET | `/advisor/admin/quota` | Quota report |
| GET | `/advisor/admin/metrics` | Prometheus-style text metrics |
| POST | `/advisor/admin/faults` | Test-only provider-fault injection |
| POST | `/advisor/admin/validate` | Validate knowledge and curriculum files |
| POST | `/advisor/admin/cache/clear` | Clear semantic answer cache |
| POST | `/advisor/admin/embedding/test` | Test embedding generation |
| POST | `/advisor/admin/embedding/switch` | Switch embedding provider/model and reindex |
| POST | `/advisor/admin/capacity` | Run concurrent capacity test |

Evaluation routes:

- `GET /advisor/eval/questions`
- `POST /advisor/eval/run`
- `GET /advisor/eval/runs/{run_id}`

OpenAPI is enabled at `/docs`, `/redoc`, and `/openapi.json` unless disabled by a future configuration change.

## gRPC API

Package: `advisor.v1`

The `advisor.proto` contract defines `AdvisorService` and `MarketDataService`.

### Student-facing methods

| Method | Behavior |
|---|---|
| `Ask` | Server-streaming advice events |
| `CompareCv` | Structured CV/job comparison |
| `UpsertUserProfile` | Cache a user profile |
| `DeleteUser` | Delete profile and memory |
| `ExtractMemories` | Return extracted facts and summary |
| `GetStatus` | Service status |

### Admin methods

| Method | Required key |
|---|---|
| `ReindexKnowledge` | `x-admin-key` |
| `SetModel` | `x-admin-key` |
| `GetModelConfig` | `x-admin-key` |
| `ListProviders` | `x-admin-key` |
| `ProbeProviders` | `x-admin-key` |
| `GetUsage` | `x-admin-key` |

The metadata headers are:

```text
x-service-secret: <SERVICE_SECRET>
x-admin-key: <ADMIN_KEY>
```

Admin calls use gRPC `UNAUTHENTICATED` when a required key is missing or wrong.

### Ask event encoding

`AskEvent` contains:

- `type`: event name
- `data_json`: JSON object

Internal gRPC event data is JSON-serialized with `ensure_ascii=False`.

## Tools

### Market-data tools

The following tools call the backend and are read-only:

| Tool | Backend operation |
|---|---|
| `get_cluster_demand` | `GET /api/v1/analytics/cluster-demand` |
| `get_top_skills` | `GET /api/v1/analytics/top-skills` |
| `get_demand_trend` | `GET /api/v1/analytics/demand-trend` |
| `search_jobs` | `GET /api/v1/jobs` |
| `get_job` | `GET /api/v1/jobs/{key}` |

The backend contract requires analytics responses to include `as_of`. The backend calculates percentages; the model never computes or transforms them.

Backend calls use:

- Circuit breaking after repeated failures.
- Two retries by default.
- Exponential/backoff delays.
- A total budget of eight seconds.
- A seven-day last-good cache.
- Stale-data annotation after 48 hours.
- gRPC by default, with HTTP used when a test transport is injected.

If backend calls fail, the service can use a recent cached result, but it marks the result as stale. If no cache exists, it returns an unavailable result and visible limitations.

### Knowledge and web tools

| Tool | Behavior |
|---|---|
| `search_knowledge` | Hybrid vector and BM25 keyword search |
| `web_search` | Search Wikipedia or Tavily |
| `web_fetch` | Fetch only a URL previously returned by web search |
| `get_curriculum_progress` | Completed, current, and upcoming curriculum modules |
| `get_skill_gaps` | Compare curriculum coverage with live demanded skills |
| `search_user_memory` | Search the current user's facts and summaries |

Web fetching rejects private and local networks, limits the response to 200 KB, strips it to 4000 text characters, blocks redirects beyond three hops, and only permits HTTP(S).

Technical lookups prefer configured general web providers such as Tavily and favor documentation results. Empty or unusable results advance to the next available provider within the deadline. The response distinguishes empty results from unavailable providers. Search providers receive the question only, and the privacy checks can block questions that contain identifying information.

## Knowledge and curriculum

### Knowledge base

Files are under `knowledge_base/`.

The corpus has nine categories. The `type` filter uses the front-matter values shown below.

| Directory | Metadata type |
|---|---|
| `faq/` | `faq` |
| `framework/` | `framework` |
| `guides/` | `guide`, `tool` |
| `recruiters/` | `recruiter` |
| `curriculum/` | `curriculum` |
| `industry/` | `industry` |
| `research/` | `research` |
| `recommendations/` | `recommendations` |
| `ai_literacy/` | `ai_literacy` |

Markdown front matter requires `id`, `title`, `type`, `cluster`, `status`, and `last_reviewed`. IDs must be unique, dates use `YYYY-MM-DD`, and clusters use the five career-cluster identifiers or `all` or `core`. Only valid documents with `status: approved` enter the vector and BM25 indexes.

All 55 documents are approved for development and RAG evaluation. The platform FAQ reflects the implemented dashboard and job board, and the Docker and Postman guides link to their official documentation. Research and historical market evidence retain their supplied provenance, limitations, and preliminary labels. See [RESEARCH_EVIDENCE.md](RESEARCH_EVIDENCE.md) and [CHANGELOG.md](CHANGELOG.md) for the review details.

Indexing:

1. Loads and validates knowledge files.
2. Chunks each file.
3. Adds the chunks to a BM25 keyword index.
4. Builds embeddings.
5. Stores vectors in Qdrant or the in-memory/fake vector store.
6. Marks the collection ready.

Search combines vector cosine and keyword ranking using reciprocal-rank fusion. Weak hits are hidden and can trigger web fallback.

After editing the corpus, call `POST /advisor/admin/validate`, then `POST /advisor/admin/reindex`. Check `GET /advisor/status` for `index.state=ready` and clear the semantic cache via `POST /advisor/admin/cache/clear` before evaluation. An embedding switch requires rebuilding because the active embedding model must match the index model.

### Curriculum

The curriculum is read from `curriculum/curriculum.yaml`. It contains a program and semester modules, each with skills, topics, clusters, level, and optional status.

The skill glossary at `data/skills_glossary.txt` is generated from the [IRP taxonomy owned by Scraper](../Scraper/src/classifier/taxonomy/skills.json). Run `python ml-services/Scraper/scripts/export_taxonomy.py --check` from the repository root to check consistency. Curriculum validation ensures:

- Semester IDs follow `year.semester`.
- Skills exist in the canonical glossary.
- Clusters are valid.
- Module levels and structure are valid.

The service status reports `curriculum_status=ok` or `unavailable`. Use `/advisor/admin/validate` to inspect issues.

The packaged YAML contains the University of Vavuniya BICT Honours 2020/2021 programme, with 50 listed modules across eight semesters. Its competency mapping is provisional. Modules retain the original handbook labels in `handbook_skills`. The separate `skills` list contains the canonical labels used to compare curriculum coverage against market demand. The same reviewed aliases normalize incoming market labels. A market skill without a mapped curriculum match is reported as missing from the mapping. Actual teaching and student mastery require separate evidence.

Registration and Profile capture the university, faculty, year, semester, and optional career cluster. The backend maps the University of Vavuniya Technological Studies selection to the supported programme and version. Other faculties, external students, independent learners, and accounts without an academic selection use general retrieval that excludes institution-specific material. A saved career cluster can personalize general guidance independently of curriculum eligibility.

## Memory and privacy

### Profile cache

`ProfileStore` caches profiles in SQLite for trusted callers. The platform backend reads its own profile store for each authenticated streaming request and sends the current profile with the request. Redis recent turns are scoped to the authenticated user, session, and saved profile context. Deleting a profile through AdvisorService removes the local profile and vector memories.

The platform retains browser-local transcripts and a short Redis window for conversational context. The extraction endpoint, profile store, and user-scoped vector memory are infrastructure for a future durable chat and consent workflow. See the [context and retrieval audit](ADVISORSERVICE_CONTEXT_AND_RETRIEVAL_AUDIT.md) and [implementation report](ADVISORSERVICE_IMPROVEMENT_REPORT.md).

### Consent

Memory operations are skipped when:

- `remember=false`
- `consent.store_memory=false`
- There is too little new student text
- A memory extraction model is unavailable

### Fact extraction

Only student statements are considered. Extracted facts are limited to:

- `target_cluster`
- `skill_claim`
- `goal`
- `constraint`
- `preference`
- `correction`

Code validation rejects:

- Assistant-only statements
- Personal identifiers
- Prompt-injection text
- Facts not grounded in the student's words
- Confidence below `0.5`
- Facts longer than 200 characters

Facts use the same topic to replace an earlier fact, duplicates are removed, summaries are redacted and length-limited, and the fact cap defaults to 50.

### Personal-provider policy

Providers can declare `personal_data_ok=true`. The platform uses personal profile details, saved academic progress, career preferences, memory rows, and recognized personal text only with eligible models. If none is available, the advisor can omit saved profile details and give general guidance. A question that itself contains recognized private information requires an eligible model.

CV text is also redacted before model processing and can fall back entirely to local skill coverage matching if no CV-capable model is available.

## Model routing and providers

Providers are configured with a name, kind, model, API-key environment variable, context window, token cap, tool capability, streaming capability, and personal-data policy.

Default hosted providers:

| Name | Kind | Model |
|---|---|---|
| `groq-gpt-oss-20b` | OpenAI-compatible | `openai/gpt-oss-20b` |
| `gemini-flash-lite` | Gemini | `gemini-flash-lite-latest` |
| `openrouter-free` | OpenAI-compatible | `cohere/north-mini-code:free` |

Default local Ollama providers:

| Name | Model |
|---|---|
| `ollama-mistral-7b` | `mistral:7b` |
| `ollama-qwen3-8b` | `qwen3:8b` |
| `ollama-deepseek-r1-8b` | `deepseek-r1:8b` |

Local providers are disabled unless enabled by deployment configuration.

### Tiers

| Tier | Intended use |
|---|---|
| `small` | Fast triage, writer, and verification |
| `large` | More capable advice and hard answers |
| `local-fast` | Fast private/local models |
| `local-reason` | Local reasoning model |

The router:

1. Builds a candidate chain from the tier and fallback tiers.
2. Removes disabled, cooling-down, or incapable providers.
3. Checks personal-data eligibility.
4. Reroutes on provider errors.
5. Applies quotas and a health cooldown.
6. Records usage and latency.

Streaming provider failures can emit `reset` once and try a replacement provider to avoid displaying a partial failed answer.

## Runtime configuration

Runtime configuration is stored in `/data/runtime_config.json` by default. It is loaded over `DEFAULT_RUNTIME` and can be changed through the admin APIs.

Examples of configurable settings:

- Provider tier order and fallback order
- Provider enabled and personal-data flags
- LLM budgets per difficulty
- Tool-call and wall-clock budgets
- History length
- Cache threshold and TTL
- Verifier behavior
- Tool-failure message
- Backend timeouts and stale thresholds
- Web provider order and cache duration
- Embedding provider/model
- Memory fact cap and retention
- Rate and input limits

The runtime configuration rejects patches containing secret-like keys. API keys remain environment variables and are never persisted in the runtime JSON.

Provider changes made through `/advisor/admin/model` apply immediately to the in-memory router. Ollama enablement in deployment configuration (`OLLAMA_*_7B/8B`) is deployment-managed and cannot be overridden by that route.

## Persistence

The Docker volume `/data` contains:

| File | Purpose |
|---|---|
| `profiles.sqlite` | Cached student profiles |
| `ledger.sqlite` | Provider usage and audit ledger |
| `tool_cache.sqlite` | Last-good backend market results |
| `runtime_config.json` | Persistent runtime configuration |

Additional state:

- Vector knowledge and memory may be stored in Qdrant or a memory store.
- Semantic answer-cache entries are process memory.
- Provider health and rerouting counters are process memory.
- Rate limits are process memory.
- Web search results are process memory.
- Evaluation run state is process memory.

Container restarts clear process-memory caches and counters but retain SQLite and persisted Qdrant data.

## Security

- Every gRPC call requires `x-service-secret`.
- Admin gRPC calls require `x-admin-key`.
- REST routes require `X-Service-Secret`.
- Admin REST routes require both headers.
- Secret comparisons use constant-time matching.
- Runtime admin patches reject secret/token/password-style keys.
- Logs pass through redaction helpers.
- Retrieved content is delimited and marked untrusted.
- Web fetches reject private/internal hosts and redirects.
- Profile and memory searches are scoped by user ID.
- User memory is disabled by explicit consent.
- Personal data is sent only to eligible providers.
- CV comparison rejects demographic or identity assumptions and discourages fabricated experience.

Never commit `.env`, `secrets.txt`, or API keys.

## Configuration

`Settings.from_env()` reads these variables.

### Required

| Variable | Description |
|---|---|
| `SERVICE_SECRET` | Shared secret for service and backend calls |
| `ADMIN_KEY` | Separate key for administration |

### Servers

| Variable | Default |
|---|---|
| `GRPC_HOST` | `0.0.0.0` |
| `GRPC_PORT` | `50052` |
| `REST_HOST` | `0.0.0.0` |
| `REST_PORT` | `8001` |
| `ENABLE_REST` | `true` |

### Storage and data

| Variable | Default |
|---|---|
| `DATA_DIR` | `/data` |
| `KNOWLEDGE_DIR` | `knowledge_base` |
| `CURRICULUM_PATH` | `curriculum/curriculum.yaml` |
| `GLOSSARY_PATH` | `data/skills_glossary.txt` |
| `QDRANT_URL` | empty (memory store) |

### Providers and embeddings

| Variable | Default/meaning |
|---|---|
| `GROQ_API_KEY` | Enables Groq provider |
| `GEMINI_API_KEY` | Enables Gemini provider |
| `OPENROUTER_API_KEY` | Enables OpenRouter provider |
| `TAVILY_API_KEY` | Enables Tavily web search |
| `OLLAMA_BASE_URL` | `http://ollama:11434` |
| `OLLAMA_MISTRAL_7B` | `0` or `1` deployment flag |
| `OLLAMA_QWEN3_8B` | `0` or `1` deployment flag |
| `OLLAMA_DEEPSEEK_R1_8B` | `0` or `1` deployment flag |
| `OLLAMA_PULL_STATE_DIR` | Directory containing model-pull markers |
| `EMBEDDING_PROVIDER` | `ollama` or `gemini` |
| `EMBEDDING_MODEL` | `nomic-embed-text` in Compose defaults |
| `ADVISOR_USE_FAKES` | Run fake providers for tests |
| `ENABLE_EMBEDDING_ADMIN` | Exposes embedding test/switch routes |

### Backend and logging

| Variable | Default |
|---|---|
| `BACKEND_GRPC_TARGET` | `backend:50053` |
| `BACKEND_BASE_URL` | `http://backend:8000` |
| `LOG_LEVEL` | `INFO` |

Copy `.env.example` to an appropriate secrets file and never commit the populated file.

## Running locally

From `ml-services/AdvisorService`:

```powershell
uv sync
$env:SERVICE_SECRET="local-service-secret-long"
$env:ADMIN_KEY="local-admin-key-different"
$env:ADVISOR_USE_FAKES="1"
$env:ENABLE_REST="1"
python -m advisor
```

For a normal Windows PowerShell setup, set `DATA_DIR` to a real local directory:

```powershell
$env:DATA_DIR="D:\tmp\advisor-data"
New-Item -ItemType Directory -Force $env:DATA_DIR | Out-Null
```

Then call the health route:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8001/advisor/health"
```

Call an authenticated endpoint:

```powershell
$headers = @{
  "X-Service-Secret" = $env:SERVICE_SECRET
  "Content-Type" = "application/json"
}

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8001/advisor/ask" `
  -Headers $headers `
  -Body '{"question":"What is Docker?","user_id":"test-user","session_id":"test-session"}'
```

The result is SSE; PowerShell's `Invoke-RestMethod` may not expose live streaming well. Use `curl.exe -N` or the gRPC client for interactive streaming:

```powershell
curl.exe -N -H "X-Service-Secret: $env:SERVICE_SECRET" `
  -H "Content-Type: application/json" `
  -d "{\"question\":\"What is Docker?\",\"user_id\":\"test-user\",\"session_id\":\"test-session\"}" `
  http://127.0.0.1:8001/advisor/ask
```

## Docker Compose

From `ml-services/`:

```powershell
docker compose --env-file secrets.txt up -d --build
docker compose ps
docker compose logs -f advisor
```

Services:

- `advisor`: REST/SSE and gRPC
- `qdrant`: vector database
- `ollama`: optional local embeddings/chat models
- `scraper`: separate platform scraper service

Compose exposes:

| Service | Local binding |
|---|---|
| Advisor REST | `127.0.0.1:8001` |
| Advisor gRPC | `127.0.0.1:50052` |
| Qdrant | `127.0.0.1:6333` |
| Scraper REST | `127.0.0.1:8002` |
| Scraper gRPC | `127.0.0.1:50051` |

The Compose configuration starts `qdrant` and requires a complete `secrets.txt` containing service secrets and optional provider keys.

Stop:

```powershell
docker compose down
```

To remove volumes and all persisted state:

```powershell
docker compose down -v
```

## Testing and evaluation

### RO8 research handover

The handover records the frozen development configuration and separates automated results from pending human scores. The reviewer package contains 75 Phase 2 responses, 141 blinded Phase 3 responses, the development answer key, and evidence with provenance. The 25 held-out cases remain reserved until the development review is complete and explicit authorization is recorded.

[Final technical report](evaluation/handover/FINAL_TECHNICAL_REPORT.md) · [Final evaluation report](evaluation/handover/FINAL_EVALUATION_REPORT.md) · [Reviewer package](evaluation/handover/REVIEWER_PACKAGE.zip) · [Freeze and reproducibility instructions](evaluation/handover/REPRODUCIBILITY.md)

Phase 4 audits the 216 saved development responses and adds a frozen answer-quality rubric, resumable AI-assisted scoring, question-level comparisons and a blinded review package. The completion report records scored coverage, missing data and the authorization gate for the held-out run. [Phase 4 completion report](evaluation/phase4/ADVISORSERVICE_EVALUATION_COMPLETION_REPORT.md) · [Artifact inventory](evaluation/phase4/ARTIFACT_INDEX.md) · [Blinded review package](evaluation/phase4/BLINDED_HUMAN_REVIEW.zip)

Run the Python tests:

```powershell
cd ml-services\AdvisorService
uv run pytest
```

The test suite covers configuration/auth, provider adapters and routing, knowledge and curriculum, web tools, backend tools, spelling, orchestration, gRPC/REST, and entrypoint behavior.

Run the evaluation question set through an admin REST call:

```powershell
$headers = @{
  "X-Service-Secret" = $env:SERVICE_SECRET
  "X-Admin-Key" = $env:ADMIN_KEY
  "Content-Type" = "application/json"
}

Invoke-RestMethod -Method Get `
  -Uri "http://127.0.0.1:8001/advisor/eval/questions" `
  -Headers $headers

$run = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8001/advisor/eval/run" `
  -Headers $headers `
  -Body '{"ids":["..."]}'

Invoke-RestMethod -Method Get `
  -Uri "http://127.0.0.1:8001/advisor/eval/runs/$($run.run_id)" `
  -Headers $headers
```

Evaluation checks intent, tool inclusion/exclusion, answer text, notes, source count, LLM-call limits, corrected-text behavior, clarifying questions, and unsupported-number limitations.

The calls above default to the legacy YAML suite. The research suite lives in [evaluation/](evaluation/) beside the knowledge corpus. Use `GET /advisor/eval/questions?suite=development` to list its 75 development cases, and send `{"suite":"development"}` to `POST /advisor/eval/run` to run them. Optional `ids` must belong to the development split. Hold the 25 reserved cases for a separately authorized run.

The development runner uses synthetic profiles with memory writes disabled and records tool outcomes, source markers, the final answer after stream resets, and latency. Retrieval metrics use the first five ranked chunks from the first knowledge search, deduplicated by document ID. The denominator includes source-bearing cases that bypassed search, apart from deterministic curriculum lookups. Candidate sources guide retrieval measurement. The protocol and rubric define human review of prose answers, citations, security, and personalization. The API's development pass count covers automated checks only. See the [integration verification report](evaluation/INTEGRATION_REPORT.md) for measured results and the [controlled comparison protocol](evaluation/CONTROLLED_COMPARISON.md) for reproduction and reviewer export commands.

## Troubleshooting

### Startup exits with code 2

Set both required secrets and ensure they differ:

```text
SERVICE_SECRET
ADMIN_KEY
```

### Knowledge index is building or unavailable

- Check `/advisor/status`.
- Verify `KNOWLEDGE_DIR`, approval/status front matter, and Markdown validity.
- Call `/advisor/admin/validate`.
- Call `/advisor/admin/reindex` after changing files.
- Confirm the embedding provider/model is reachable.

### The model has no providers

- Set at least one provider API key.
- Inspect `/advisor/admin/providers`.
- Enable an Ollama model in `ollama-models.env` and Compose.
- Run `/advisor/admin/probe`.

### Personal answers are not personalized

- Verify the account has saved the intended details in Profile.
- Confirm a provider in the active model tier has `personal_data_ok=true`.
- For institution-specific advice, check the saved faculty and semester and the loaded programme and curriculum version.
- Memory lookup has a separate `consent.store_memory` setting. The platform keeps it disabled.

### Market numbers are missing

- Confirm `BACKEND_GRPC_TARGET` points to the backend market-data service.
- Check backend credentials and `X-Service-Secret`.
- Validate the backend contract in `contracts/backend_tools.openapi.yaml`.
- Look for `unavailable`, `stale`, or `empty` tool/answer notes.

### Web search does not work

- Set `TAVILY_API_KEY` or rely on Wikipedia.
- Check provider order and cooldown state in `/advisor/admin/providers`.
- Search and fetch calls are separate: the model must search first, then fetch an approved URL.

## Project layout

```text
ml-services/AdvisorService/
├── README.md
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── .env.example
├── contracts/
│   └── backend_tools.openapi.yaml
├── curriculum/
│   └── curriculum.yaml
├── data/
│   ├── skills_glossary.txt
│   └── skill_aliases.txt
├── knowledge_base/
│   ├── faq/
│   ├── framework/
│   ├── guides/
│   ├── recruiters/
│   ├── curriculum/
│   ├── industry/
│   ├── research/
│   ├── recommendations/
│   └── ai_literacy/
├── evaluation/
├── src/
│   ├── advisor/
│   │   ├── app.py                 # dependency assembly
│   │   ├── orchestrator.py        # main Ask pipeline
│   │   ├── cv_comparison.py
│   │   ├── agents/
│   │   ├── cache/
│   │   ├── config/
│   │   ├── curriculum/
│   │   ├── knowledge/
│   │   ├── memory/
│   │   ├── safety/
│   │   ├── server/
│   │   │   ├── grpc_service.py
│   │   │   └── rest/api.py
│   │   └── tools/
│   └── ml_common/
│       ├── auth.py
│       ├── embeddings/
│       ├── providers/
│       ├── quota/
│       └── vectorstore/
└── tests/
```
