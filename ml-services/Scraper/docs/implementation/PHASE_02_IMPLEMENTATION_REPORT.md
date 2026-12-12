# Phase 02 implementation report

Phase 02 keeps the existing collection process and adds advisory matching, better source diagnostics, explainable skill context and optional secure logo discovery. The [audit](PHASE_02_SCRAPER_AUDIT.md) records the original behavior and reasons for each change. The [backend handover](PHASE_02_BACKEND_HANDOVER.md) covers activation and Phase 03.

## Processing and compatibility

| Existing behavior | Updated behavior | Reason for change | Compatibility impact |
|---|---|---|---|
| The worker reads seen keys and calls `ScrapeLatest`. Sources collect concurrently, apply known-key optimizations, and return a merged batch. | When enabled, Scraper requests the index after collection and before enrichment. Same ID, exact normalized title and bounded near-title hints travel with the same rows. | Give the backend preliminary candidates with only two fields from each indexed job. | Existing request field 2, scheduling, manual trigger, Redis lock, source options, `is_new`, stream shape and persistence rules remain in use. Index failure does not filter the batch. |
| Source parsers accept malformed cards or sometimes treat failures as empty pages. | Validate source fields and links, stop repeated pages, and report failed or partial collections separately. | Preserve usable results and make ingestion diagnostics interpretable. | Endpoints, search terms, filters, limits and known-key optimizations retain their existing defaults. Raw exception details are replaced by safe categories. |
| Skill mentions all qualify for the same scoring signal. | Explicit mentions carry inferred broader IDs and separate mandatory, desirable, negated, reference or uncertain context. Negated mentions retain their display name and contribute no cluster weight. | Retain technology evidence without claiming every mention is a requirement. | Existing skill-name fields remain available. New context and evidence are additive. |
| Weighted title and skill labels choose a cluster. | Preserve weights, thresholds, ordering and heuristic formula. Add a 3-point adjacent-title signal for DevSecOps, MLOps, Cloud Security and Data Platform titles. Keep existing direct title hits at 5. Clearly nontechnical role titles with no technical duties go to Other. | Expose interdisciplinary evidence and avoid classifying accounting postings by stacked tool mentions alone. | The same six identifiers remain. Scores for certain postings change. Uncertain records remain in the stream. |
| Optional logo discovery follows unvalidated redirects and trusts response headers. | Verify names and websites, pin public DNS results, validate each redirect and inspect bounded raster responses. Bound cache size, retries and elapsed enrichment time. | Avoid false matches, private-network requests and invalid assets. | The same discovery providers and enrichment position remain. The stricter acceptance policy can reduce logo coverage. |

## Reverse service and limits

`scraper.v1.JobIndexService.ListJobIndex` is registered on the backend's existing listener alongside the market service. The API reads `Job.key` and `Job.title` in a short PostgreSQL session. Pages have an exclusive key cursor and up to 150 records. The client caps reception at 512 KiB per message and 5,000 rows per collection, uses a two-second page deadline, retries transient failures once, and applies a ten-second total budget. This is one logical retrieval per run. The page sequence is advisory and may see concurrent changes. There is no separate listener, startup dependency, database migration, or Scraper database connection.

The request flag is off by default. The worker logs a missing or degraded summary on opt-in, including when an older Scraper omits the new fields. The existing seen-key snapshot and aggregation remain in production use. As a result, some previously observed postings still arrive without freshly retrieved descriptions. The backend records no revision or vacancy decision in Phase 02.

Both `jobs.proto` copies and their stubs were updated additively. The original outbound service still uses its prior Compose network settings. The reverse call uses a dedicated secret in metadata. The status and optional release and evidence fields reach the backend client, while legacy clients can continue reading original fields.

## Data normalization and diagnostics

- ITPro preserves the full meaningful description and accepts relative links and bounded redirects at the existing domain. LinkedIn validates job links, compares parsed UTC dates, stops repeated keyword pages and honors valid retry intervals within the request budget. Rooster detects duplicate/no-progress pages and retains valid entries before a later error. Rootcode validates response shape and source IDs and URL-encodes ID path components. No new external sources or request volume increases were introduced.
- Source summaries preserve counts and error maps and add status, elapsed milliseconds, invalid records where observed, merge-level duplicates, and missing-description counts. Adapter-level `records_observed` covers returned rows plus counted malformed rows. It is not a raw upstream page impression count. Provider page and retry totals are still unreported.
- Job evidence adds normalized title, company and location, description availability, and a SHA-256 fingerprint of normalized description text. The fingerprint indicates content equality only. Original observed job fields stay in the existing slots. Source HTML is parsed through the existing adapters and raw pages are not stored.

## Taxonomy and classifier releases

The authoritative taxonomy is still **1.0.0**, **218 skills**, SHA-256 `c031add03446f9e681f24965a39a5c38636976a927bb88c65b0e2cc0cc7d2739`. Only the shared runtime API gained exact mention offsets. The existing exporter refreshed the two generated Python runtimes. The definitions and frozen legacy fingerprint are unchanged. The active classifier is `weighted-rules-2`. Extraction context is `requirement-context-1`. The original classifier remains in `classifier.legacy`, and `classifier.phase01` retains Phase 01 scoring and requires the pinned taxonomy fingerprint. Clause-local rules can leave ambiguous statements uncertain. Source categories are collection hints and are not treated as role evidence.

The classifier reports a secondary cluster when its score clears the existing minimum of 2 and reaches at least 60% of the primary score. The direct title signal remains stronger than the new adjacent title signal to preserve the existing primary where it already has stronger evidence. Desirable, generic-reference, and uncertain mentions retain their previous weights. Only explicitly negated mentions are suppressed for scoring. These thresholds are engineering rules and have no calibrated probability interpretation.

## Logo resolver

The resolver checks list-valued Wikidata P856 claims and exact entity names and prefers active, preferred claims. Conflicting plausible identities return no logo. Search requires conservative domain matching plus matching organization or site metadata. LinkedIn checks company identity and exact hostname boundaries. Verified sites can supply a relative icon. Hunter and Google favicons remain fallbacks after identity is established. [Wikidata P856](https://www.wikidata.org/wiki/Property:P856) · [Wikidata data access](https://www.wikidata.org/wiki/Wikidata:Data_access)

HTTP reads reject unsafe schemes, credentials, ports, private and non-public IPs, and prohibited IPv4/IPv6 translations. A dedicated aiohttp resolver gives the connector checked numeric addresses while retaining the hostname for TLS. Redirects are checked hop by hop, and HTTPS cannot downgrade. Requests have size and time ceilings and no ambient proxy or cookies. Image validation uses PNG structure and CRCs, JPEG frame dimensions and markers, and ICO structures. SVG and unknown formats are rejected. This is structural raster screening, not a full image decoder. [aiohttp connector and resolver documentation](https://docs.aiohttp.org/en/stable/client_advanced.html)

The cache is keyed by normalized source company name and resolver version. Positive results expire after 24 hours, negative results after two minutes, and exception failures are retried on a later run. The cap is 512 entries. Enrichment retains its existing position, uses bounded concurrency, and times out after 20 seconds per collection. Future browser fetches of a third-party URL are outside Scraper's network controls.

## Files

- **Scraper runtime:** `src/grpc_server/{config,converters,job_index,servicers}.py`, `src/grpc_server/services/job_service.py`, `src/classifier/{classifier,extraction,phase01}.py`, `src/classifier/taxonomy/runtime.py`, `src/scraper/{models,service,logo_http,logo_image,logo_pipeline,logos}.py`, and the four existing source adapters.
- **Backend integration:** `src/backend/main.py`, `src/core/config.py`, `src/services/grpc/{job_index_server,scraper_client}.py`, and `src/workers/runtime.py`. The two gRPC source copies and their generated stubs include the additive contract.
- **Distribution and configuration:** generated `irp_taxonomy/runtime.py` files in backend and AdvisorService, the two service Compose files, and `secrets.txt.example`.
- **Tests and docs:** Phase 02 regression tests and the existing Scraper compatibility fixtures, the backend job-index test, the Scraper README, and the Scraper-owned engineering documents. No files were removed, and the repository structure stayed in place.

## Verification and performance

Commands were run from the respective services except the repository-level taxonomy check.

```text
python ml-services/Scraper/scripts/export_taxonomy.py --check
python -m pytest -q -rs --tb=short
python -m pytest -q -rs --tb=short --ignore=tests/test_controlled_evaluation.py -k "not development_eval_route and not test_eval_runner and not legacy_fixture_outages"
docker build --progress=plain --iidfile <temporary-file> .
```

| Check | Result |
|---|---|
| Scraper regression suite | 89 passed. The existing Starlette test-client dependency emitted a deprecation warning. |
| Backend regression suite | 216 passed. One community test skipped because its fixture requires concurrent database transactions. |
| AdvisorService regression suite | 199 passed. Three evaluation-runner cases were deselected and the controlled-evaluation module was excluded. |
| Docker | The production Scraper and backend images built using their existing build contexts. The classifier, logo transport, job-index bindings and backend client loaded in isolated containers with networking disabled. No full Compose rollout was performed. |
| Reverse gRPC | Real local listeners handled the reverse request while the backend client awaited the forward stream. Scraper ordering/degraded cases and backend authentication/paging were exercised with fixtures. A production PostgreSQL load test is pending. |
| Taxonomy and protocol | Export consistency, legacy manifest validation, matching proto copies and preserved field numbers passed. |

An in-memory candidate-only check used 5,000 index rows and 800 synthetic observations, with repeated titles and seven runs. Map construction plus lookups took a median of **10.22 ms** and ranged from **9.91 to 12.82 ms**. It did not measure PostgreSQL, gRPC, external requests, or whole-run latency. The previous workflow had no post-collection candidate step, so this is a step cost rather than a speedup comparison.

No live source collection, external provider lookup, or formal research evaluation was executed. The fixtures establish specified software behavior. Real-market coverage, industry skill validity, calibrated classifier accuracy and cross-platform vacancy grouping remain unmeasured.
