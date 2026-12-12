# Comparative answer-quality evaluation

The experiment has 47 questions, each answered by A (LLM only), B (LLM + RAG) and C (full AdvisorService). There are **2/47 complete AI-scored triads**. Marginal means describe the scored subset of each arm. Paired effects use only shared scored question IDs. Phase 2 observations were kept separate.

| Arm | Scored | Rejected judge attempts | Mean | Median | SD | Critical gate failure proportion | Unsupported claim proportion | First completion | Final completion | p50 / p95 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 11/47 | 19 | 2.886 | 2.500 | 1.645 | 0.000 | 0.083 (1/12) | 46/47 | 47/47 | 2.644 / 18.346 |
| B | 20/47 | 1 | 4.862 | 5.000 | 0.263 | 0.000 | 0.000 (0/47) | 47/47 | 47/47 | 1.764 / 10.280 |
| C | 17/47 | 3 | 4.882 | 5.000 | 0.219 | 0.000 | 0.000 (0/49) | 46/47 | 47/47 | 1.661 / 4.139 |

The primary measure averages correctness, relevance, completeness and usefulness. The dimension table includes career and curriculum alignment, personalization, safety, groundedness and citation. Unscored and nonapplicable counts are separate. Groundedness and citation metrics are secondary. The unsupported claim rate divides unsupported claims by claims the judge could assess. Rejected attempts count invalid judge outputs, including provider JSON validation errors, so one response can contribute multiple rejections.

| Test contrast | Valid questions | Missing | Mean difference | Bootstrap 95% interval | Rank-biserial | p | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|
| A/B/C | 2 | 45 | — | — to — | — | — | — |
| B-A | 6 | 41 | 2.167 | 0.667 to 3.500 | 0.857 | 0.0938 | 0.2812 |
| C-A | 4 | 43 | 1.375 | 0.375 to 2.375 | 1.000 | 0.1250 | 0.2812 |
| C-B | 9 | 38 | -0.028 | -0.278 to 0.222 | -0.100 | 1.0000 | 1.0000 |

Each contrast subtracts the second named arm from the first, so a positive C-B favors C on the scored pairs. The Friedman result uses complete triads and is withheld below ten. The script computes exact pairwise Wilcoxon tests with midranks and Holm correction across the primary contrasts. The question-level bootstrap uses 10,000 draws. With few pairs or all tied scores, the interval may be narrow even when substantial uncertainty remains. Incomplete pairs and triads may be nonrepresentative. An estimate from the available subset cannot determine whether C improves full-cohort answer quality. Genuine review is pending.

The original operational run completed 139/141 first attempts and recovered both failures on retry, for 141/141 final completions. The latency column uses first attempts. The CSVs also record selected-attempt latency and recovery counts. B and C matched Hit@5 at 46/47 and MRR at 0.8528. Both missed the candidate source in E090. Phase 3 fixed arm order, transient infrastructure differences, a single generated answer per cell and shared development authorship limit generalization. [Accepted operational comparison](../COMPARATIVE_EVALUATION_REPORT.md)

[Operational figure](figures/phase3_operational.pdf) · [Paired quality figure](figures/phase3_paired_quality.pdf)

[Score coverage by arm](figures/phase3_score_coverage.pdf)

[Arm summary](comparative_quality_summary.csv) · [Dimension scores](comparative_dimension_scores.csv) · [Paired statistics](comparative_statistical_analysis.csv) · [Question-level table](comparative_question_level_results.csv)
