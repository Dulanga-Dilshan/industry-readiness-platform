# V4 compatibility smoke test

**Decision: pending.** Accepted 1/6 ratings across 2 requests.
The accepted ratings contain 1 numeric pairs and 0 unavailable claim assessments.
Accepted E029 sentinel: False. Provider schema error observed: False.
Last outcome: `429_daily_quota`.

The frozen gate requires six valid ratings, both claim-assessment branches, the independently accepted
E029 attribution flag, and no provider schema error. Passing smoke ratings are included in the corrective
pilot with their original attempt history.

[Frozen specification](V4_EVALUATOR_SPECIFICATION.md) · [Machine-readable decisions](validation_results.json)
