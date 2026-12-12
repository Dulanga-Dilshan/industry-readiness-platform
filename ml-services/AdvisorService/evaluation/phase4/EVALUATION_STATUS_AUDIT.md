# AdvisorService evaluation status audit

All 216 nonempty selected responses join to their raw answers, original development questions, evidence records and configuration labels. Phase 2 contains 75 distinct questions. Phase 3 contains one A, B and C response for each of 47 questions. Retry attempts are separate. The 25 reserved cases were counted from split metadata.

| Artifact | Verified findings |
|---|---|
| Phase 2 | 75, 47 and 8 attempts across three waves. First pass 28/75. Retained 75/75, Hit@5 57/58 (98.3%), MRR 0.8807. |
| Phase 3 | 141 cells, 143 attempts and 144 requests including preflight. A and C each completed 46/47 initially, B completed 47/47. All recovered. B and C each scored 46/47 (97.9%) Hit@5 and 0.8528 MRR. |
| Incompatible setup | 16 failed endpoint attempts retained separately. |
| Evidence | Phase 2 includes recorded sources and ranks. The original handover labels 183 records matched to frozen chunks and 34 recovered through fixture replay. Phase 3 includes captured candidate and selected excerpts. |
| Golden material | Development questions, expected answers and candidate sources match the frozen repository files. |
| Models and prompts | Phase 2 used multiple endpoints across retries. Phase 3 pinned Gemini 3.1 Flash-Lite catalog version 3.1-flash-lite-05-2026. Model settings, prompt versions and hashes are available. |
| Human review | Both prior blinded templates are available. The audited templates contain zero reviewer identities. |
| AI-assisted review | Existing analysis accepts reviewer annotations. The repository had no model-based judge for the 216 saved responses. |
| Frozen implementation | 55 approved documents, 74 chunks at fingerprint a38fcbce19b468bd, and 50 modules across eight semesters. The competency mapping is provisional. Frozen files and raw logs matched recorded checksums. |

Phase 4 reuses the original answer key, rubric and analysis, the accepted run records, the blinded IDs, the archived evidence and the held-out gate. Its supplementary scoring and analysis code is outside production runtime.

Current reruns passed 182 AdvisorService, 191 Backend, and 35 Scraper tests. The main Backend run skipped the community concurrency test on SQLite. That test passed in a separate run against disposable PostgreSQL, with a pytest cache write warning. Svelte’s static check returned zero errors and warnings, and the production build passed. Docker parsed the Compose graph and showed no running platform services at audit time. Browser journeys and genuine participant evaluation remain outstanding.

[Machine-readable audit](audit.json) · [Prior research handover](../handover/FINAL_EVALUATION_REPORT.md) · [Raw run inventory](../handover/RAW_RUNS.md)
