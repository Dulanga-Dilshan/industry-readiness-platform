# AdvisorService RO8 final evaluation handover

The development evaluation is complete for the accepted automated measurements. Human scoring and the final 25-case held-out execution are pending.

## Development results

| Evaluation | First-attempt completion | Retry-assisted recoveries | Final completion | Selected Hit@5 | Selected MRR |
|---|---:|---:|---:|---:|---:|
| Phase 2 live full service | 28/75 | 47/47 failed cases | 75/75 | 57/58 (98.3%) | 0.8807 |
| Phase 3 A · LLM only | 46/47 | 1/1 failed case | 47/47 | — | — |
| Phase 3 B · LLM + RAG | 47/47 | 0 needed | 47/47 | 46/47 (97.9%) | 0.8528 |
| Phase 3 C · Full AdvisorService | 46/47 | 1/1 failed case | 47/47 | 46/47 (97.9%) | 0.8528 |

Phase 2 is a pooled development result across three live attempts with different provider conditions. Phase 3 is the controlled comparison. Both matched failures in Phase 3 recovered with the same pinned model. B and C produced identical ranked document lists in the 47 cases, with `E090` the shared expected-source miss. The apparent latency differences are descriptive and reflect the fixed execution order and transient provider conditions. [Phase 2 integration report](../INTEGRATION_REPORT.md) · [Phase 3 results and protocol](../COMPARATIVE_EVALUATION_REPORT.md) · [Machine-readable tables](automated-and-pending.json)

## Method and review status

The paired comparison used the same questions, model, temperature and primary writer token limit. A received the question and baseline instructions. B added retrieved evidence. C used the full service pipeline. Hit@5 and reciprocal rank use the original candidate sources and first five chunks deduplicated by document. Completion, tool invocation, request outcomes, latency, and retrieval are automated observations. Correctness, faithfulness, citation support, applicable personalization, security, and claim judgments require annotated review. Genuine human ratings and AI-assisted ratings are reported separately by the analysis script. Both are pending. Inter-rater agreement and paired quality differences require overlapping ratings.

There are 75 Phase 2 responses and 141 blinded Phase 3 responses. Phase 3 excerpt traces were captured during generation. Phase 2 has original source references, retrieval document IDs, answer text and tool traces. The package labels the 183 source records matched to frozen chunks and the 34 source records reconstructed through offline fixture replay. The 141 Phase 3 rows represent 47 questions repeated across three configurations. They are paired observations. [Reviewer copies and instructions](review/) · [Separate analysis key](review-analysis-key.json) · [Original rubric](../evaluation_rubric.md)

## Held-out and limitations

No held-out responses or scores are available. Execution remains reserved until development review is complete and the owner independently authorizes this freeze. The reserved cohort is part of the same research package, so independent expert-authored external validation is still needed for generalization. Candidate source lists are partial, genuine human judgments are outstanding, live evaluations use synthetic market data and profiles, and a single paired run cannot estimate stability across model draws. Phase 2 evidence reconstruction cannot reproduce every exact prompt excerpt. Provider access and exact serving infrastructure remain external dependencies.

[Raw run inventory](RAW_RUNS.md) · [Reproducibility and held-out procedure](REPRODUCIBILITY.md) · [Final technical report](FINAL_TECHNICAL_REPORT.md)
