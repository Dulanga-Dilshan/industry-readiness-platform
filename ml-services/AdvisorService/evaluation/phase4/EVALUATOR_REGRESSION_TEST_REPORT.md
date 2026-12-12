# Evaluator regression test report

Executed locally on December 9, 2026. The provider tests used `httpx.MockTransport` and synthetic data.

| Verification | Actual outcome |
|---|---|
| AdvisorService `python -m pytest -q tests` | 182 passed |
| Backend `python -m pytest -q` | 191 passed, one skipped on SQLite |
| Backend concurrency test on disposable loopback PostgreSQL 16 | 1 passed. The test that was skipped on SQLite was executed separately. |
| Scraper `python -m pytest -q` | 35 passed. One Starlette test-client deprecation warning. |
| Phase 4 `python -m pytest -q evaluation/phase4` | 20 passed |
| Frontend `npm.cmd run check` | 0 errors and 0 warnings |
| Frontend `npm.cmd run build` | Passed with the Node adapter |
| Offline evaluation verification | Original mappings, source IDs and markers, frozen inputs and all 75 scores were revalidated. |

The Phase 4 tests cover no-source and no-citation cases, valid source attribution, unresolved markers, unsupported claims, invalid excerpts, strict schema and score range checks, N/A handling, checkpoint contention and prefixes, attempt exhaustion, interrupted state recovery, accepted-rating deduplication, quota cooldown, temporary backoff, status classification, arm mapping, aggregation, paired statistics, missingness, and agreement. The mock runner exercises transport and provider behavior. Live Groq scoring and the proposed V2 evaluator were not executed during this audit.
