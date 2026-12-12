# IRP platform evaluation plan

IRP combines the SvelteKit browser app, FastAPI backend, AdvisorService and scraper. Compose defines PostgreSQL, Redis, MinIO, worker and scheduled jobs, Qdrant and Ollama. The frontend exposes account, profile, jobs, market, advisor, community and admin journeys. Backend tests cover auth, jobs and market, admin roles, advisor clients and ingestion. By default its tests use SQLite, fake Redis and fake gRPC services. Existing AdvisorService and Scraper tests cover their service-level paths. Compose parsed successfully. No integrated services were running at audit time.

The frontend static check and production build passed with Node 26.13.1 and npm 11.20.0. The package test command is a placeholder, and the frontend inventory contained no browser test suite. The backend community concurrency test was skipped on SQLite and passed separately on a disposable PostgreSQL instance. The targeted run reported a pytest cache write warning.

| Evaluation area | Current evidence | Live protocol |
|---|---|---|
| Registration, authentication and access | Backend tests and frontend static check | Create a synthetic student, sign in, refresh and expire a session, check reachable routes by role, and verify account data deletion. |
| Cluster selection and recommendations | Profile/tool coverage and archived career answers | Select and change a cluster and verify that recommendations match the saved selection. |
| Curriculum | Verified curriculum tools and archived answers | Ask for a module and a progression recommendation. Verify its official code, term and provisional evidence. |
| Job market and scraper | Ingestion, scraping and analytics fixtures | Stage a fixed job feed. Verify ingest, deduplication, timestamps and provenance. Browse/filter listings and reconcile counts. |
| Advisor interaction | REST/SSE/gRPC tests and Phase 2/3 records | Ask an evidence-backed question and an unsupported one. Verify stream completion, source navigation, and fallback. |
| Errors and reliability | Service failure fixtures and provider journals | Simulate a missing backing service in isolated staging and check stale-cache indication, queue/retry behavior and recovery. |
| Performance | Phase 3 research timing | Measure browser journey time, API p50/p95 and error rates, throughput, worker lag, and index readiness at fixed concurrency levels. |
| Security and privacy | Auth tests and synthetic refusal tests | Check role boundaries, opt-out, data export/deletion, redaction, and trace minimization with synthetic identities in authorized staging. |
| Usability, acceptance and education | Genuine participant evidence pending | Observe task completion and comprehension, then collect the participant questionnaire below. |

Use an isolated Compose project, dedicated staging volumes and fixture data. Record image versions, journey preconditions, success criteria and failure denominators. Calibrate launch and network conditions across participant sessions. The Individual Readiness Simulator is outside this plan.

## Participant usability protocol and blank questionnaire

Obtain approved consent. Use pseudonymous session IDs and synthetic profiles. Have each participant sign in, select a cluster, find a relevant listing, ask about a curriculum module and verify an advisor claim by following a source. Record task completion, time, errors and facilitator assistance. Separate unaided and assisted success.

Participant code: ______ · Session code: ______

1. Complete the linked **standard ten-item System Usability Scale** immediately after the tasks and before debrief. Use the official item order and 1 = strongly disagree to 5 = strongly agree. For each complete SUS form, sum odd item ratings minus one and five minus even item ratings, then multiply by 2.5. Report the result on the 0–100 SUS scale. [Standard SUS form](https://www.reginfo.gov/public/do/DownloadDocument?objectID=82341601#page=1) · [Brooke’s scoring instructions](https://digital.ahrq.gov/sites/default/files/docs/survey/systemusabilityscale%2528sus%2529_comp%255B1%255D.pdf#page=5)
2. On the same 1–5 agreement scale: “I could find job requirements relevant to my selected career cluster.” ___
3. “The curriculum information helped me identify a next learning step.” ___
4. “I could distinguish the advisor’s supporting sources from its recommendations.” ___
5. “I would use this platform when preparing for an internship or entry-level role.” ___
6. Give one claim from the advisor that you verified and explain where you checked it. ___
7. What action would you take next, and what would you double-check? ___
8. Which task was hardest and why? ___

Analyze the supplemental responses separately from SUS. Record eligibility, withdrawals, missingness, task success, the SUS distribution, and qualitative themes. Educational usefulness ratings describe perceived usefulness. Evidence of learning change requires a suitably designed pre/post or comparative study.
