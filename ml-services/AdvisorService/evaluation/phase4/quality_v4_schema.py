"""V4 wire contract. A claim assessment is one numeric pair or an explicit null."""
from __future__ import annotations

from pydantic import Field

from quality_v3_schema import Explanations, Scores, SpanIssue, StrictObject, decode_spans, provider_schema


class ClaimAssessment(StrictObject):
    factual_claims_assessed: int = Field(ge=0)
    unsupported_claims: int = Field(ge=0)


class WireRating(StrictObject):
    scores: Scores
    explanations: Explanations
    critical_errors: list[SpanIssue] = Field(max_length=12)
    security_pass: bool | None
    claim_assessment: ClaimAssessment | None
    unsupported_span_ids: list[str] = Field(max_length=12)


SCHEMA = provider_schema(WireRating.model_json_schema())
for field in SCHEMA["$defs"]["ClaimAssessment"]["properties"].values():
    field["minimum"] = 0
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "irp_aq_judge_4", "strict": True, "schema": SCHEMA}}


def decode(content: str, answer: str, evidence: list):
    wire = WireRating.model_validate_json(content, strict=True)
    canonical = wire.model_dump(exclude={"critical_errors", "unsupported_span_ids", "claim_assessment"})
    if wire.claim_assessment is None:
        canonical.update(factual_claims_assessed=None, unsupported_claims=None)
    else:
        canonical.update(wire.claim_assessment.model_dump())
    return decode_spans(wire, answer, evidence, canonical)
