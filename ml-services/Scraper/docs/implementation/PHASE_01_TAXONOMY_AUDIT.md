# Phase 01 taxonomy audit

| Consumer | Existing dependency |
|---|---|
| Scraper | `classifier/skills.py` defines names, alias regexes and cluster weights. `rules.py` owns title patterns, and `classifier.py` owns weighting, thresholds and tie breaks. Each regex matches independently, which can count a shorter skill inside a longer one. |
| Backend | `core/skills.py` is a manual export of scraper names. URL filters resolve names before exact SQL queries. Ingestion stores scraper-provided strings in `JobSkill` and increments `DailySkillCount`. Analytics and the market gRPC service group the stored labels. |
| AdvisorService | The separate glossary feeds spelling, curriculum validation, and local CV comparisons. The CV fallback uses independent regexes. Curriculum YAML includes reviewed local mappings and separate handbook labels. Knowledge retrieval uses domain terms as spelling and routing hints, and the approved documents remain its evidence. |
| Frontend | Job and market pages compare profile skills and returned skill labels by lowercase strings. API and protobuf contracts expose skill names in string fields. |
| Packaging | Compose uses service-local Docker contexts. Each Python image copies its `src` tree, and the frontend build bundles its own source. |

The legacy aliases include Grafana→Prometheus, Burp Suite→Metasploit, NIST→ISO 27001, dbt→Airflow, Juniper→MikroTik, and CCNP→CCNA. React Native has its own row but also triggers React. GitHub is an alias for Git and can be counted inside GitHub Copilot. Several other rows group tools with their ecosystem, general competencies, standards, or competing products.

The original source files are frozen under the scraper's `classifier.legacy` package. PostgreSQL retains its original display-label rows and aggregates. Phase 01 provides a version and fingerprint at runtime without adding database columns or changing wire contracts.

## Current job-processing workflow

1. Celery Beat checks whether collection is due and queues `ingest.run`. The backend admin route queues the same task with an admin trigger. The worker acquires Redis `lock:ingest` with a 30-minute expiry. Backend API and worker use the same application image but run independently.
2. `run_ingest` commits the run row, reads the full `SeenJobKey` set, and closes the SQL session before calling `ScrapeLatest`. The backend client sends all known keys in request field 2. It buffers the streamed postings and expects a final summary. The unary request and streamed messages have a 16 MiB gRPC limit. A retry can start the entire scrape again after an unavailable service or deadline.
3. Scraper passes known source IDs into source adapters. LinkedIn and ITPro skip detail requests for known IDs. Rooster and Rootcode already obtain descriptions from their listing payloads. `scrape_all` runs sources concurrently, records individual source failures, and merges records by source-qualified key. The job service adds optional logos and classifies only unseen keys. The gRPC stream ends with source counts and errors.
4. The worker opens a new SQL session. `_pick_new` discards rows marked known, rows present in the original snapshot, and repeated keys within a returned batch. Existing rows are left untouched, including where an adapter fetched changed text. The current `Job` model has no last-seen field. PostgreSQL keys are unique by source-qualified ID. Historical counts use the posting date or collection date and store the original cluster and skill labels. Current rows and seen keys have separate retention policies, and pruning current rows leaves daily aggregates intact.
5. The backend stores successful rows and source diagnostics when some sources fail. A partial run with successful results can be returned as the latest data timestamp. There is no final description comparison, revision history, or cross-platform vacancy grouping in the current path.

The backend already starts an independent `grpc.aio` listener for Advisor's read-only `MarketDataService`. That listener is the proposed home for a separate typed Scraper job-index service. The two current `jobs.proto` copies match and have reproducible generators. There is no equivalent lightweight reverse index RPC today. The [job processing specification](JOB_PROCESSING_SPECIFICATION.md) documents the proposed changes and their test boundary.
