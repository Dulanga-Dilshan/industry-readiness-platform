# Frozen IRP-AQ-judge-4 specification

V4 makes one wire-contract change. The two independently nullable claim counts become the required `claim_assessment` field. Its value is either null or a closed object containing `factual_claims_assessed` and `unsupported_claims`, both required nonnegative integers. Strict local decoding preserves null and zero distinctly, verifies that unsupported claims do not exceed assessed claims, and requires original answer spans for positive unsupported counts. Bad records are rejected as returned. [Groq strict structured outputs](https://console.groq.com/docs/structured-outputs)

The evaluator is Groq `openai/gpt-oss-120b` on the authorized free account, temperature zero, low reasoning, strict JSON Schema and a 2,200-token output cap. The V3 answer spans, applicability mask, enum, source attribution validation, IRP-AQ-1 primary composite and Phase 4 statistical procedures are retained. The prior generation answers and manifests are untouched. The V4 manifest fingerprints exact prompt, packets, schema and cohorts. Equal wire protocol and packet are required to reuse a score.

The provider schema enforces structure and count minima. Relationships between counts, evidence-span identity, unresolved marker identity, count/evidence consistency, nonblank explanations and source-specific applicability are checked locally. An assessment count is still a model judgment. The schema and cross-field validators cannot prove that every claim was counted correctly.

## Frozen compatibility smoke test

Use six responses from the corrective pilot, two per configuration. A uses E029 for its unresolved marker and E078 for source-free advice with an unavailable-claim precedent. B uses E047 and E035 for cited, assessable material. C uses E069 and E086 for cited recommendations and limited evidence. Packets omit configuration labels. The seed and request order are unchanged.

Pass only with six accepted ratings, at least one numeric pair and one genuinely unavailable assessment, an accepted independent E029 fabricated-citation flag, and zero provider schema errors. An HTTP 400 schema rejection stops the smoke run. Allow three identical starts per review, paced at least 20.5 seconds apart. No correction prompts, slot repairs or fallbacks apply. Preserve the smoke stage's original attempts when counting eligible ratings toward the pilot.

## Unchanged pilot and confirmation

Use the archived 36-response corrective cohort and the same independent 18 responses. Retain the existing numerical V3 thresholds, lower-level validation, successful E029 pilot sentinel and V1 overlap gate. Smoke must pass before pilot. Pilot must pass before confirmation. Both pilot and confirmation must pass before the 216-response run. Stop on daily quota and keep the checkpoint. Separate V4 scoring from all previous versions. [Corrective pilot rules](../v3/V3_PILOT_PROTOCOL.md) · [Independent confirmation rules](../v3/V3_CONFIRMATION_PROTOCOL.md)
