# AI-assisted answer-quality evaluation

**Run status: partial.** The frozen judge returned valid scores for **75/216** responses, including **27/75** in Phase 2 and **48/141** in Phase 3. **141** remain unscored. The last request reached the free account’s daily quota. Remaining eligible responses can resume from the journal when the quota resets. Groq supplied a retry-after interval of 495 seconds at the time of rejection.

The resumed run added **1** valid ratings from 3 requests. The original 74 ratings and earlier attempt records were verified against their checkpoint hashes.

The judge used GPT-OSS 120B through Groq on the owner-confirmed free account. It received blinded question-answer packets with the frozen assessment criteria, archived evidence and separate reference excerpts. The labelling and source context may still make arm identity inferable. The request configuration was temperature 0, low reasoning effort and at most 2,200 completion tokens. Packet order is seeded with 20261209. The provider returned openai/gpt-oss-120b for 75 accepted responses and 32 distinct system fingerprints. Each accepted response records its fingerprint in the raw journal when the provider supplied one.

| Measure | Value |
|---|---:|
| Requests started | 117 |
| Retry requests started | 23 |
| Scores accepted on first attempt | 61 |
| Scores accepted after retries | 14 |
| Schema-valid accepted results | 75 |
| Journaled completed requests | 117 |
| Recorded token usage on accepted results | 207480 |
| Cached prompt tokens on accepted results | 65280 |
| Estimated reference cost for one pass at published developer rates | US$1.10 |

Execution window: 2026-12-09 13:17:33 to 2026-12-09 14:07:18 (Sri Lanka time).

| Request outcome | Attempts |
|---|---:|
| `400` | 1 |
| `400_provider_json_validation` | 3 |
| `429` | 8 |
| `429_daily_quota` | 2 |
| `invalid_response` | 28 |
| `scored` | 75 |

Scores were validated for shape, ranges, applicability and answer excerpts. Failed requests and rejected responses remain in the execution journal. Among the unscored cases, 2 reached the three-attempt limit. At least 10 invalid responses assigned a source-specific score without evidence or attribution. Earlier requests captured outcome classes only. The missing ratings may differ systematically from accepted ratings. No scores were imputed. The evaluator differs from the Phase 3 generator and from the smaller GPT-OSS checkpoint used for some Phase 2 responses.

## Rejection analysis

The rejection rate is rejected judge returns divided by accepted plus rejected judge returns. Provider JSON-constraint failures count as rejected returns. Rate limits and other provider or transport errors are counted separately. Each attempt contributes once, so a response with retries can contribute multiple attempts.

| Phase | Arm | Rejected / returns | Source applicability | Answer excerpt | Schema | Local without detail | Provider JSON | Rate limit | Other provider or transport |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| phase2 | C | 8/35 (22.9%) | 0 | 0 | 4 | 1 | 3 | 6 | 1 |
| phase3 | A | 19/30 (63.3%) | 10 | 1 | 1 | 7 | 0 | 1 | 0 |
| phase3 | B | 1/21 (4.8%) | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| phase3 | C | 3/20 (15.0%) | 0 | 0 | 1 | 2 | 0 | 3 | 0 |

Configuration A had 10 confirmed failures where the judge assigned a groundedness or citation score to an answer without a source packet or recognized source attribution. This is an applicability failure. The judge can still assess technical correctness independently using the reference evidence. Excerpt failures occur when a quoted issue cannot be found in the generated answer. Schema failures include invalid field types. The generic HTTP 400 and older local rejections lack enough detail to determine their cause. The journal does not establish which individual source-specific dimension caused each applicability failure. The original prompt, rubric, and validation gates were preserved. [Rejection counts and rates](evaluator_rejection_summary.csv)

The 27/75 scored Phase 2 responses have a primary mean of 4.731 and median of 5.000 on the 1–5 scale. These describe the scored Phase 2 subset. [Phase 3 paired comparison](COMPARATIVE_QUALITY_EVALUATION_REPORT.md)

Judge request timing is in the separate execution journal. [Groq free limits and caveats](https://console.groq.com/docs/rate-limits) · [Phase 2 scores](phase2_ai_quality_scores.csv) · [Phase 3 scores](phase3_ai_quality_scores.csv) · [Raw accepted ratings](ai_evaluation_results.jsonl) · [Request journal](ai_evaluation_execution_log.jsonl) · [Unscored response inventory](unscored_responses.csv) · [Manifest](evaluator_manifest.json)
