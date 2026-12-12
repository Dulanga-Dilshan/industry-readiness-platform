# Human–AI agreement

**Pending independent human review.** Existing review artifacts contain blank templates. No human score, agreement coefficient, or expert endorsement has been measured.

Run the analysis with genuine same-rubric files via the optional reviewer paths under the human input argument. The script joins opaque review IDs, validates case identity and range, and measures overlap by phase and dimension. It computes exact agreement, within-one agreement on ordinal scores, mean absolute difference, quadratic-weighted Cohen’s kappa, Spearman correlation, and binary critical-gate agreement. With multiple reviewers it also reports pairwise human–human comparisons. Historical 0–2 reviews use the existing handover analysis and separate denominators.

Exact agreement is strict at adjacent categories. Within-one agreement can conceal bias. Absolute difference measures magnitude without chance correction. Kappa depends on rating prevalence and is undefined if expected disagreement is zero. Spearman measures ordering and is undefined with constant ratings or inadequate overlap. Critical gate comparisons use binary classifications. Check overlap and review error evidence before interpreting aggregate agreement.

[Machine-readable status](human_ai_agreement.json) · [Reviewer instructions](reviewer/HUMAN_REVIEW_GUIDE.md)
