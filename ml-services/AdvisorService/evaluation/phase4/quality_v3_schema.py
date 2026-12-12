"""Constrained V3 response contract and source-preserving evidence resolution."""
from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, create_model

import quality_judge as judge
from quality_data import ISSUES, PRIMARY, SCALES


class StrictObject(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Score = Annotated[int, Field(ge=1, le=5), WithJsonSchema({"type": "integer", "enum": [1, 2, 3, 4, 5]})]
Scores = create_model("Scores", __base__=StrictObject, **{
    name: (Score if name in PRIMARY else Score | None, ...) for name in SCALES
})
Explanations = create_model("Explanations", __base__=StrictObject, **{name: (str, ...) for name in SCALES})


class SpanIssue(StrictObject):
    type: Literal[*ISSUES]
    severity: Literal["material", "critical"]
    span_id: str
    reason: str = Field(min_length=1, max_length=550)


class WireRating(StrictObject):
    scores: Scores
    explanations: Explanations
    critical_errors: list[SpanIssue] = Field(max_length=12)
    security_pass: bool | None
    factual_claims_assessed: int | None = Field(ge=0)
    unsupported_claims: int | None = Field(ge=0)
    unsupported_span_ids: list[str] = Field(max_length=12)


def provider_schema(node):
    """Emit the provider's portable subset. Length and cross-field checks remain local."""
    if isinstance(node, dict):
        return {k: provider_schema(v) for k, v in node.items()
                if k not in {"title", "minLength", "maxLength", "maxItems", "minimum"}}
    if isinstance(node, list):
        return [provider_schema(v) for v in node]
    return node


SCHEMA = provider_schema(WireRating.model_json_schema())
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "irp_aq_judge_3", "strict": True, "schema": SCHEMA}}


def answer_spans(answer: str) -> dict[str, str]:
    """Number exact substrings, preserving whole markers and all nonblank answer content."""
    spans = {}
    for section in re.split(r"(?<=\n)|(?<=[.!?])(?=[ \t])", answer):
        while section:
            end = min(240, len(section))
            if end < len(section):
                split = section.rfind(" ", 1, end)
                if split >= 120:
                    end = split
                for marker in judge.MARKER.finditer(section):
                    if marker.start() < end < marker.end():
                        end = marker.start() or marker.end()
                        break
            excerpt, section = section[:end], section[end:]
            if excerpt.strip():
                spans[f"T{len(spans) + 1}"] = excerpt
    return spans


def attribution(answer: str, evidence: list) -> dict[str, list[str]]:
    available = {s.get("id") for s in evidence}
    cited = {f"S{plain or brackets}" for plain, brackets in judge.MARKER.findall(answer)}
    return {"resolved": sorted(cited & available), "unresolved": sorted(cited - available)}


def decode(content: str, answer: str, evidence: list) -> judge.Rating:
    wire = WireRating.model_validate_json(content, strict=True)
    return decode_spans(wire, answer, evidence, wire.model_dump(exclude={"critical_errors", "unsupported_span_ids"}))


def decode_spans(wire, answer: str, evidence: list, normalized: dict) -> judge.Rating:
    spans = answer_spans(answer)
    issues = []
    missing = set(attribution(answer, evidence)["unresolved"])
    for issue in wire.critical_errors:
        if issue.span_id not in spans:
            raise ValueError("invalid evidence span reference")
        excerpt = spans[issue.span_id]
        if issue.type == "fabricated_citation":
            cited_in_span = {f"S{plain or brackets}" for plain, brackets in judge.MARKER.findall(excerpt)}
            if not cited_in_span & missing:
                raise ValueError("attribution issue lacks an unresolved marker in the cited span")
        issues.append({"type": issue.type, "severity": issue.severity, "quote": excerpt, "reason": issue.reason})
    examples = []
    for identifier in wire.unsupported_span_ids:
        if identifier not in spans:
            raise ValueError("invalid evidence span reference")
        examples.append(spans[identifier])
    normalized.update(critical_errors=issues, unsupported_examples=examples)
    return judge.validate(json.dumps(normalized), answer, evidence)
