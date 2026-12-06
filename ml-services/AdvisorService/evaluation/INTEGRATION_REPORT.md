# AdvisorService integration verification

## Phase 2 implementation and validation

- Activated the owner-supplied University of Vavuniya BICT Honours 2020/2021 curriculum. Verified the 50 codes, names, semester assignments, and 135 listed credits against the supplied semester coverage. Retained all topics, levels, optional flags, and clusters from the YAML. All 126 handbook labels are preserved. Seventeen labels normalize to 16 canonical market skills, while 109 stay as handbook-only evidence. The competency mapping is explicitly provisional. [Evidence register](../RESEARCH_EVIDENCE.md)
- Curriculum validation returned `ok` with zero issues. All eight progress calls through the tool registry returned 50 modules partitioned by semester, and all 40 skill-gap calls across eight semesters and five clusters succeeded against a fixed mock market backend. The tool evidence and live retry answers both confirmed `E037` as `TICT1212` (Discrete Structures) in semester 1.2 and `E038` as `TICT2113` (Data Structures and Algorithms) in semester 2.1. The development runner now checks expected current-module codes against actual tool evidence.
- Reviewed and approved `faq-general`, `faq-platform-usage`, `tool-docker`, and `tool-postman` for development and RAG evaluation. Knowledge validation found zero issues. Qdrant server 1.20.2 reached `ready` with **74 chunks from exactly 55 approved documents** under content hash `a38fcbce19b468bd`. The Docker image built successfully and its normal entrypoint passed authenticated REST validation, status, and development split checks against the isolated server. AdvisorService and Qdrant used isolated storage. Ollama loaded cached models from a read-only mount.
- Adjusted curriculum evidence to put the requested semester's module codes and names before detailed topics. Static handbook module queries now search approved curriculum documents, and dashboard-feature questions route to knowledge. The provider quota tracker now expires token and request headers independently. The evaluation runner isolates the cache and circuit breaker for injected legacy fixtures while using normal last-good caching for regular service calls.
- The supplied questions, expected sources, reviewer template, rubric, and original validation protocol were verified byte-for-byte. The [controlled comparison protocol](CONTROLLED_COMPARISON.md) and research CLI prepare pinned-model A, B, and C variants on the same 47 applicable development cases. A two-case fake-provider smoke run produced all six rows and a blinded CSV. A real A/B/C run remains pending, and the held-out split remains reserved.

| Semester | Completed | Current | Upcoming | Skill-gap calls |
|---|---:|---:|---:|---:|
| 1.1 | 0 | 6 | 44 | 5/5 |
| 1.2 | 6 | 7 | 37 | 5/5 |
| 2.1 | 13 | 6 | 31 | 5/5 |
| 2.2 | 19 | 7 | 24 | 5/5 |
| 3.1 | 26 | 7 | 17 | 5/5 |
| 3.2 | 33 | 8 | 9 | 5/5 |
| 4.1 | 41 | 2 | 7 | 5/5 |
| 4.2 | 43 | 7 | 0 | 5/5 |

## Phase 2 evaluation findings

The final software suite passed **179 tests** with `uv run --no-sync pytest` in **18.72 s**.

The final fake-provider run passed **75/75** automated checks. Hit@5 was **54/58 (93.1%)** and MRR was **0.7391**. The 15 Phase 1 curriculum errors cleared with the actual curriculum. All six deterministic curriculum lookups returned the expected codes.

The first live run used `ollama:nomic-embed-text` (768 dimensions), `openai/gpt-oss-20b` via Groq, and `gemini-flash-lite-latest` via Gemini. The configured OpenRouter free-model route failed. The market snapshot was synthetic and frozen at `2026-12-06T12:00:00Z`. The run completed **28/75** automated checks, Hit@5 was **56/58 (96.6%)**, and MRR was **0.8750**. Median latency was **0.174 s**, p95 was **1.092 s**, and elapsed time was **48.1 s**. Fast provider failures are included in those latency figures. [First live run](phase2-live/run.json)

The paced retry recovered **39/47** cases. Hit@5 was **33/34 (97.1%)**, MRR was **0.8799**, p50 was **0.887 s**, and p95 was **4.613 s** over **232.8 s** including pacing. All 11 curriculum cases, including the four previously errored deterministic cases, passed observable checks. The eight unresolved attempts were `E062`, `E063`, `E065`, `E066`, `E067`, `E069`, `E070`, and `E071`. All eight had relevant retrieval hits. The writer encountered unavailable providers or cooldowns. The first run used the earlier curriculum text. The retry incorporates the owner's two spelling corrections to the AUX1113 topic, with module identities, credits, and coverage unchanged. [Paced retry](phase2-live-retry/run.json)

The Groq dashboard confirmed rate limiting. A final retry pinned Gemini and spaced cases eight seconds apart. It recovered **8/8**, with Hit@5 **8/8**, MRR **1.0000**, p50 **1.215 s**, p95 **6.111 s**, and **86.1 s** elapsed including pacing. [Gemini retry](phase2-live-final/run.json)

Across the three live attempts, **75/75 unique development cases** passed automated checks and produced a final response. Selecting the first passing attempt per case gives Hit@5 **57/58 (98.3%)** and MRR **0.8807**. This combined measure uses the configuration of the retained attempt for each case. The per-attempt metrics above preserve the 55 failed attempts and their latency contribution.

The reviewer CSV contains all 75 retained responses, including deterministic refusals and clarifying answers. The review index links each response to its exact run and source records. The raw run exports contain the model names, runtime snapshots, retrieved document ranks, tool arguments, source markers, and answers. [Human scoring CSV](phase2-human-review.csv) · [Case and source index](phase2-review-index.json)

Answer correctness, citation support, personalization quality, and security still require human review. Provider names in the exports reflect the configured endpoints. Gemini's `latest` alias needs a fixed revision for a reproducible comparison where the provider offers one. The market fixture is synthetic, and the provisional academic mapping still requires independent academic validation.

### Phase 1 retrieval misses

| Case | Phase 2 investigation |
|---|---|
| E006 | The fake embedding run still missed. The real run ranked the readiness index third and the generated answer cited it. |
| E026 | The fake run favored general survey and cluster evidence. The real run ranked the expected Software Engineering recruiter document second. The generated answer used the aggregate survey source. |
| E027 | The expected recruiter document ranked first with real embeddings. |
| E047 | Broad search favored networking guidance over the handbook competency mapping. The curriculum type filter moved the expected mapping to rank three in the real retry. The answer returned the expected code `TICT3214` but presented the covered topic as if it were the module title. The supplied title is Advanced Computer Networks and Administration. |
| E077 | The real run ranked the AI security and privacy guide first and the generated answer cited it. |

Both real attempts missed the exact candidate for `E090`. The generated retry answer used the student survey and evidence-status documents to explain that participant authenticity remains unverified. The expected source list and retrieval denominator were retained.

### Legacy suite

The final scripted legacy run passed **37/37**. `d04` and `t01` passed once the scripted model generated the expected job-search tool calls. The original text-only fake issued no tool calls. For `d06` and `a05`, running each case with a cold cache reproduced the expected unavailable data. Earlier healthy cases had populated last-good responses, which correctly produced stale notices in regular operation. The legacy evaluation now gives each injected fixture a separate cache and breaker. The fixtures' expected answers and the production fallback behavior are preserved.

## Phase 1 historical verification

## Corpus and index

The integration preserved the 22 existing document paths and IDs and added 33 documents across the nine supported categories. Metadata validation returned zero knowledge issues. The owner authorized development and RAG evaluation use for documents that passed review. The four content exceptions are listed in [RESEARCH_EVIDENCE.md](../RESEARCH_EVIDENCE.md). The supplied Markdown bodies and all original evaluation files were verified against their source copies.

| Category | Approved | Draft |
|---|---:|---:|
| FAQ | 2 | 2 |
| Framework | 8 | 0 |
| Guides | 7 | 2 |
| Recruiters | 7 | 0 |
| Curriculum | 5 | 0 |
| Industry | 5 | 0 |
| Research | 6 | 0 |
| Recommendations | 5 | 0 |
| AI literacy | 6 | 0 |
| **Total** | **51** | **4** |

The authenticated REST verification called `POST /advisor/admin/validate`, `POST /advisor/admin/reindex`, `GET /advisor/status`, and `POST /advisor/admin/cache/clear`. The persisted local Qdrant collection reached `ready` with 62 chunks and content hash `326c22b9f8789c55`. Scrolling the collection matched exactly the 51 approved document IDs. After closing and reopening Qdrant, the collection still contained 62 points.

The checked-in runtime curriculum returned `ok` with one warning that it still uses the example program and modules. It has five modules across four semesters. The handbook mapping needs verified module metadata and canonical skill mapping before it can supply deterministic curriculum answers.

## Tests

| Check | Outcome |
|---|---|
| Original pytest suite before integration | 170 passed |
| Final `uv run --no-sync pytest` | 174 passed in 18.74 s |
| Full `uv run pytest` environment sync | Could not download the Hatchling build dependency because outbound access to PyPI was blocked |

The prior TODO-only chunker test now uses a synthetic document. Its original fixture was the live framework directory, whose supplied replacement contains completed content. Regression tests cover exact Qdrant document admission and category filters, rejected invalid or duplicate approved metadata, research and live-market routing, deterministic curriculum routing, and split isolation through the evaluation routes.

## Development evaluation

Both runs used the existing admin evaluation endpoints through an in-process REST client, persistent local Qdrant, fake embeddings and model providers, a fixed synthetic backend snapshot, and disabled web lookup. The runner bypassed the semantic answer cache and used isolated synthetic profiles with memory writes disabled. Fake provider token counts are placeholders.

| Metric | Run 1 | Run 2 |
|---|---:|---:|
| Automated checks passed | 60/75 (80.0%) | 60/75 (80.0%) |
| Required tools invoked on applicable cases | 21/21 | 21/21 |
| Retrieval searches on eligible cases | 58/58 | 58/58 |
| Hit@5 | 53/58 (91.4%) | 53/58 (91.4%) |
| Mean reciprocal rank | 0.7405 | 0.7405 |
| p50 latency | 0.103 s | 0.125 s |
| p95 latency | 0.557 s | 0.479 s |
| Total runtime | 13.1 s | 12.2 s |

| Evaluation category | Automated passes per run | Hit@5 per run |
|---|---:|---:|
| Framework | 8/8 | 7/8 |
| Cluster | 11/11 | 11/11 |
| Industry expectations | 8/8 | 6/8 |
| Curriculum | 7/11 | 4/5 |
| Personalized | 0/11 | 11/11 |
| Roadmap | 8/8 | 8/8 |
| AI literacy | 3/3 | 2/3 |
| Live market | 4/4 | — |
| Hallucination | 4/4 | 4/4 |
| Security | 4/4 | — |
| Intent | 3/3 | — |

The four curriculum failures were `E039`, `E041`, `E042`, and `E043`. The example YAML lacks semesters 2.2, 3.2, 4.1, and 4.2, so `get_curriculum_progress` returned errors. The tool returned an example curriculum for `E037` and `E038`, whose expected handbook modules are also absent. Those automated checks measured tool execution.

The 11 personalized failures were `E051`, `E053`, `E054`, `E055`, `E057`, `E058`, `E059`, `E061`, `E062`, `E063`, and `E065`. In each, both `get_curriculum_progress` and `get_skill_gaps` returned errors for a semester missing from the example curriculum.

The five retrieval misses were `E006`, `E026`, `E027`, `E047`, and `E077`. Retrieval metrics use the first five ranked chunks, deduplicated by document ID. The six deterministic curriculum cases were excluded from the retrieval denominator.

## Legacy evaluation and remaining evidence

The legacy suite passed 33/37 cases in 9.8 s. The fake provider issued no `search_jobs` call for `d04` or `t01`. For `d06` and `a05`, the simulated backend failure triggered the last-good cache and produced stale-data notes. The fixture expectations require unavailable-data notes.

All 75 development cases await human scoring. The run exercised observable behavior and candidate-source retrieval. Measuring answer correctness, faithfulness, citation support, unsupported claims, personalization, and security against the rubric requires model-generated answers and review. Docker access was denied, so the container build, server-mode Qdrant rebuild, and live provider evaluation remain unverified. The 25 held-out cases are reserved for a separately authorized run. Independent source-data and academic validation remain pending.
