# IRP job processing specification

This document combines the shipped Phase 02 collection behavior and the proposed Phase 03 persistence design. The [Phase 02 report](PHASE_02_IMPLEMENTATION_REPORT.md) records verification. Future comparison thresholds are provisional engineering defaults.

## Ownership

| Service | Responsibility |
|---|---|
| Scraper | Collect and parse sources, preserve the observed posting, normalize fields, suppress exact repeated observations within a batch, generate preliminary duplicate hints, extract explicit skills, assess IT relevance, classify the career cluster, discover logos when enabled, and report per-source diagnostics. |
| Backend | Own PostgreSQL, index queries, persistent source postings and descriptions, final duplicate decisions, vacancy groups, revisions, write transactions, idempotency, and historical and current market analytics. |
| AdvisorService | Retrieve evidence and provide career guidance and CV–job interpretation. |

## Phase 02 · Collection and preliminary matching

1. Scheduled and admin-triggered Celery runs continue to call `ScraperService.ScrapeLatest`. The worker records the run and releases its database session before waiting on the stream.
2. Scraper completes collection and available detail retrieval before requesting the backend index. Known LinkedIn and ITPro IDs still use the previous skip optimization. The description-availability indicator distinguishes a known-key skip from a missing detail. The batch merge still keeps the first record per source-qualified key. Conflicting revisions and freshness-based resolution belong to Phase 03.
3. With the index option enabled, Scraper requests a bounded current job index over the existing backend gRPC listener. Each entry contains only its source-qualified key and title, ordered by key. The client stops after 5,000 entries and reports truncation. This light index can miss an exact key outside the scanned pages. Old `SeenJobKey` entries remain a backend-only persistence concern.
4. Scraper builds in-memory maps keyed by source-qualified ID and normalized title. Use Unicode normalization, case folding, and whitespace normalization. For potential near-title matches, use informative shared title tokens to shortlist candidates and apply token overlap only to that shortlist. A provisional ceiling is 20 near-title comparisons and 10 returned candidate IDs per job, with exact key hits ranked first. A shared title or prior source ID never suppresses a row or its description. Every observation required for revision detection still travels to the backend.
5. Extract skills and classify using the local versioned taxonomy. Preserve both taxonomy and classifier versions, optional logo results and diagnostics. Reuse a result only for identical normalized classification input under the same taxonomy and classifier release. Report index completeness and otherwise return collected jobs and successful source results as usual.

### Shipped additive gRPC contract

The typed `JobIndexService.ListJobIndex` is registered on the backend's existing internal gRPC server. Both `jobs.proto` copies and generated stubs include the additive fields. Existing field numbers and endpoints are preserved.

| Message or RPC | Proposed contract |
|---|---|
| `ListJobIndex(JobIndexRequest) -> JobIndexPage` | A read-only query using an exclusive key cursor and requested page size. Each page uses its own short read session. |
| `JobIndexPage` | Repeated entries with `key` and `title` only, plus a next-page cursor. Scraper reports truncation in the scrape summary. |
| `ScrapeLatestRequest` | `use_job_index = 5` is off by default. `known_keys = 2` continues to drive the pre-collection optimization. A missing summary status identifies an older peer. |
| `ClassifiedJob` | Add candidate IDs and processing evidence, including description availability, fingerprint and normalized matching fields, after `company_logo_url = 15`. Preserve the existing key, source identity, description and display skill list. |
| `ScrapeSummary` | Add index status, structured source diagnostics, taxonomy version and fingerprint, classifier version and extraction version after `errors = 4`. Report degraded indexing independently of partial source collection. |

Use a dedicated Scraper-to-backend service credential on the private network. Phase 02 caps pages at 150 rows, at 512 KiB on the client, and at 5,000 rows per run. Cursor length follows the existing key limit. A database transaction does not span pages. Results are hints that may become stale during collection. Phase 03 may add a separately bounded exact-key lookup if measurements show a need.

Start with a two-second page deadline, one retry for transient transport or deadline errors with jitter, and a ten-second total index budget. Resume from the last successful cursor. Authentication or validation failures are terminal for the index attempt. For an unavailable or truncated index, report the reason and scope and return all gathered descriptions and observations. The receiving backend must explicitly select safe authoritative processing or retry and retain the collection for processing. Degraded processing must never mean the database was empty.

### Transition and concurrency

- Deploy the reverse service on the backend API process, using its own short-lived database session. The Celery worker can await the Scraper independently. Test both processes in the same integration run. Keep Scraper independent of backend startup and let a missing listener degrade collection. Avoid adding a reciprocal Compose dependency.
- In Phase 02, exercise the new transport and hints in opt-in integration runs while the current persistence path remains the production default. Test the new fields and failure statuses on a disposable backend or a read-only shadow path. Do not use an older receiver's interpretation of `is_new` to decide on revised writes. Switch production ingestion when Phase 03 can retain revisions and independently confirm every write.
- Fix retry and lease coordination during rollout. The current 30-minute Redis lease can expire before the client exhausts three 15-minute attempts. Renew only while owned, bound the total collection attempt, and stop stale workers from writing with a per-run fencing or similarly authoritative guard. A fresh database recheck and unique write keys remain necessary if two ingestion runs overlap.

## Phase 03 · Authoritative backend assessment and persistence

### Candidate selection

Before writing, batch-read exact source IDs and independently recompute candidates. Verify Scraper hint keys against current data and compatible identity metadata before loading descriptions. Use company ID or a conservative company-name key, title, location or remote scope, employment type where available, posting-date band, canonical URL, employer requisition and description fingerprint when available. Use indexed batch filters and cap candidate descriptions per incoming posting. Keep postings separate when the candidate search is inconclusive. Phase 03 can add persisted normalized keys and indexes once query plans and actual volumes justify them. There is no all-history scan per posting.

### Description comparison

1. Preserve the source description. Separately parse HTML to text, dropping script/style content and preserving paragraph boundaries. Apply NFKC, case folding and whitespace normalization. Remove repeated boilerplate only for approved, versioned source-specific lines. Keep numbers, negation, requirement qualifiers and technical tokens such as `C++`, `C#`, `.NET`, `Node.js` and `CI/CD`.
2. Compute SHA-256 over the normalized text. A matching fingerprint supports exact content equality. Empty or missing descriptions have no usable fingerprint or similarity.
3. Use token-set Jaccard and word trigram Jaccard on the same normalization. Set overlap helps with sentences reordered across the document. Trigram overlap helps distinguish changed phrases. Compare qualifiers and important requirements before grouping when the texts differ. Start by investigating token Jaccard ≥ 0.85 and trigram Jaccard ≥ 0.65 as a high-similarity band. Short descriptions and common templates demand stronger identity evidence. Record individual scores with the normalizer and comparison version. These scores are heuristics. TF-IDF and external embeddings remain outside this initial deterministic comparison.
4. Require compatible company identity and scope. Treat conflicting requisitions, employers, locations, or job types as counter-evidence. Same employer and title can still represent separate openings. For automatic cross-source grouping require a verified employer-scoped requisition or verified shared original posting URL, compatible metadata, and corroborating text or other strong identity evidence. Use date proximity as supporting context. When descriptions closely match but the identity evidence is weaker, preserve separate vacancies and record the uncertainty.

### Decision and write policy

| Decision | Conditions and action |
|---|---|
| New or distinct vacancy | New identity or evidence that a similar posting represents a different requisition. Insert the source advertisement and create a vacancy group. |
| Exact repeated source posting | Same source-qualified ID and unchanged normalized description and meaningful metadata. Refresh last observed metadata and leave revision and count records unchanged. |
| Updated source posting | Same source-qualified ID and a substantive description or posting change. Keep earlier versions and create one revision for the new observed state. Incomplete detail retrieval leaves the last verified text available. |
| Cross-platform duplicate | Strong corroborated vacancy identity. Preserve separate source advertisements and link them to the same group. |
| Possible duplicate | Weak, conflicting, missing or failed comparison evidence. Keep the jobs separate, record the reason and similarity if available, and leave the decision open. |

Record the candidate ID, title similarity, description similarity components and availability, exact fingerprint indicator, company, location, requisition and URL evidence, final category, reasoning code and algorithm version. Compare and group in the backend only. Preserve source provenance and original advertisements. Use database uniqueness for source-qualified IDs and idempotent observation, revision and count events. Re-read and lock the affected source posting and group before committing. Retry a conflicting transaction with bounded backoff. Support a later legitimate reversion to earlier content by checking the current revision and an observation key, rather than treating every reused content hash as a permanent duplicate.

Update records, revisions, group membership, and versioned counters in one short transaction. Historical posting counts remain as recorded. Publish any vacancy-level aggregate as a separately identified series with its own definition and effective date. A repeated observation, retry, or additional source advertisement for a grouped vacancy cannot increment that vacancy aggregate again. Treat a late comparison failure as inconclusive and preserve the source observation without creating an authoritative duplicate result.

## Planned test cases

The Phase 02 implementation report lists executed contract and regression tests. The Phase 03 scenarios remain planned.

| Phase | Scenario | Expected result |
|---|---|---|
| 02 | Collection ordering and reverse RPC | Source stubs finish before the reverse call. Backend responds independently while the worker awaits the Scraper. The worker holds no SQL session across the wait. |
| 02 | Paging, authentication and stubs | Stable keys, strict bounds, backward-compatible field numbers, secret validation, explicit truncation, and byte-equivalent proto definitions. |
| 02 | Index timeout, authentication failure or partial source failure | Bounded retries, clear degraded state and source diagnostics, and retention of successful job details. |
| 02 | Stale index or coincident titles | Scraper forwards description and hints for both existing IDs and title matches. It never drops a posting using those hints. |
| 03 | Exact repeated source ID and same content | No extra revision or count event, including across retries. |
| 03 | Changed description under the same source ID | One revision, with original and newer source evidence preserved. |
| 03 | Identical titles at different companies or different requisitions | Separate vacancies even when descriptions are similar. |
| 03 | Reordered sentences or formatting edits | Strong lexical similarity, with final group or revision behavior determined by identity and meaningful change. |
| 03 | Same vacancy advertised on two platforms | Two source rows, one corroborated vacancy group and one vacancy count. |
| 03 | Missing description, missing company or comparison error | No artificial similarity of 1.0 and no automatic grouping on incomplete evidence. |
| 03 | Concurrent runs, stale hints, lease expiry and duplicate retries | Backend rechecks before writing, preserves current source state, and applies each revision and count event idempotently. |
