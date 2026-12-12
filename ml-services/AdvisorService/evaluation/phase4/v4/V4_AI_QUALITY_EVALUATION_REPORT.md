# V4 AI quality evaluation

Accepted **1/216** ratings across 2 requests. Phase 2 has 0/75 and Phase 3 has 1/141. First attempts account for 1 accepted ratings and identical retries account for 0. Correction-assisted acceptance is zero. 215 responses remain unscored, including 0 exhausted reviews.

| Phase | Arm | Accepted | Rejected judge returns | Applicability rejections | Quota / rate limit |
|---|---|---:|---:|---:|---:|
| phase2 | C | 0 | — | 0 | 0 |
| phase3 | A | 0 | — | 0 | 0 |
| phase3 | B | 0 | — | 0 | 0 |
| phase3 | C | 1 | 0/1 (0.0%) | 0 | 1 |

The evaluator used the owner-confirmed free Groq account and the frozen GPT-OSS 120B model. Outcomes: 429_daily_quota=1, scored=1. Rate limits and provider transport errors are outside the return-rejection denominator. Deterministic attribution audits and accepted evaluator ratings are separate datasets.

Groq returned its daily-quota response. The last executing stage is checkpointed. The response supplied a 1175-second cooldown.



[Unscored inventory](unscored_responses.csv) · [Rejection rates](evaluator_rejection_summary.csv) · [Attribution audit](deterministic_attribution.json)
