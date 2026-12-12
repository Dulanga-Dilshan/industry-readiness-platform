"""Regression coverage for paired claim counts and frozen V4 stage gates."""
import csv
import json
from statistics import mean

import pytest

from quality_data import PRIMARY
from quality_human_analysis import paired_human_values
from quality_v3_schema import decode as decode_v3
from quality_v4 import SENTINEL, SMOKE, authorize_stage, smoke_gate
from quality_v4_schema import SCHEMA, decode
from test_quality_v3 import example


def packet(claims=None):
    r = example()
    r.pop("factual_claims_assessed")
    r.pop("unsupported_claims")
    r["claim_assessment"] = claims
    return r


def test_nullable_pair_and_canonical_conversion():
    answer = "A claim. A second claim."
    missing = decode(json.dumps(packet()), answer, [])
    assert missing.factual_claims_assessed is None and missing.unsupported_claims is None
    r = packet({"factual_claims_assessed": 2, "unsupported_claims": 1})
    r["unsupported_span_ids"] = ["T2"]
    scored = decode(json.dumps(r), answer, [])
    assert (scored.factual_claims_assessed, scored.unsupported_claims) == (2, 1)
    assert scored.unsupported_examples == [" A second claim."]
    assert mean(scored.scores[d] for d in PRIMARY) == mean(r["scores"][d] for d in PRIMARY) == 4
    assert scored.scores["citation_accuracy"] is None
    zero = decode(json.dumps(packet({"factual_claims_assessed": 0, "unsupported_claims": 0})), answer, [])
    assert zero.factual_claims_assessed == zero.unsupported_claims == 0


@pytest.mark.parametrize("bad", [
    {"factual_claims_assessed": None, "unsupported_claims": 0},
    {"factual_claims_assessed": 1, "unsupported_claims": None},
    {"factual_claims_assessed": -1, "unsupported_claims": 0},
    {"factual_claims_assessed": 0, "unsupported_claims": 1},
    {"factual_claims_assessed": True, "unsupported_claims": 0},
    {"factual_claims_assessed": 2, "unsupported_claims": False},
    {"factual_claims_assessed": 2},
    {"factual_claims_assessed": 1, "unsupported_claims": 0, "unexpected": "x"},
])
def test_invalid_claim_pairs_are_rejected(bad):
    with pytest.raises(ValueError):
        decode(json.dumps(packet(bad)), "A claim.", [])


def test_no_legacy_mixed_null_repair_and_required_field():
    old = example()
    old["factual_claims_assessed"] = None
    with pytest.raises(ValueError, match="inconsistent claim counts"):
        decode_v3(json.dumps(old), "A claim.", [])
    with pytest.raises(ValueError):
        decode(json.dumps(old), "A claim.", [])
    r = packet()
    del r["claim_assessment"]
    with pytest.raises(ValueError):
        decode(json.dumps(r), "A claim.", [])


def test_exact_spans_and_applicability_are_enforced():
    r = packet({"factual_claims_assessed": 1, "unsupported_claims": 1})
    r["unsupported_span_ids"] = ["invented"]
    with pytest.raises(ValueError, match="invalid evidence span"):
        decode(json.dumps(r), "A claim.", [])
    r["unsupported_span_ids"] = ["T1"]
    r["scores"]["groundedness"] = 3
    with pytest.raises(ValueError, match="source-specific"):
        decode(json.dumps(r), "A claim.", [])


def test_nested_provider_schema_closes_both_counts():
    assert SCHEMA["properties"]["claim_assessment"]["anyOf"] == [
        {"$ref": "#/$defs/ClaimAssessment"}, {"type": "null"}]
    fields = SCHEMA["$defs"]["ClaimAssessment"]
    assert fields["additionalProperties"] is False
    assert fields["required"] == ["factual_claims_assessed", "unsupported_claims"]
    assert all(schema == {"minimum": 0, "type": "integer"} for schema in fields["properties"].values())
    assert "factual_claims_assessed" not in SCHEMA["properties"]


def test_smoke_and_full_remain_gated():
    assert smoke_gate([], [])["decision"] == "pending"
    assert smoke_gate([], [{"stage": "smoke", "event": "request_finished", "outcome": "400"}])["decision"] == "fail"
    outcomes = [{"review_id": i, "stage": "smoke", "rating": {"critical_errors": [
        {"type": "fabricated_citation"}] if i == SENTINEL else []},
        "wire_rating": {"claim_assessment": None if i == SENTINEL else {"factual_claims_assessed": 1, "unsupported_claims": 0}}}
        for i in SMOKE]
    assert smoke_gate(outcomes, [])["decision"] == "pass"
    outcome = next(r for r in outcomes if r["review_id"] == SENTINEL)
    outcome["rating"]["critical_errors"] = []
    assert smoke_gate(outcomes, [])["decision"] == "fail"
    with pytest.raises(ValueError, match="confirmation"):
        authorize_stage("full", {"smoke": {"decision": "pass"}, "pilot": {"decision": "pass"},
                                 "confirmation": {"decision": "fail"}})


def test_human_pipeline_requires_same_reviewer_for_complete_triad(tmp_path):
    data = {arm: {"phase": "phase3", "case": {"id": "sample"}, "raw": {"arm": arm}} for arm in "ABC"}
    path = tmp_path / "fixture.csv"

    def write(reviewer_codes):
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["review_id", "case_id", "reviewer", *PRIMARY])
            writer.writeheader()
            writer.writerows({"review_id": arm, "case_id": "sample", "reviewer": reviewer, **dict.fromkeys(PRIMARY, 4)}
                             for arm, reviewer in zip("ABC", reviewer_codes))

    write("rra")
    assert not paired_human_values(data, [path])[0]
    write("rrr")
    values, coverage = paired_human_values(data, [path])
    assert set(values) == set("ABC") and coverage == [{"case_id": "sample", "matched_reviewers": 1}]
