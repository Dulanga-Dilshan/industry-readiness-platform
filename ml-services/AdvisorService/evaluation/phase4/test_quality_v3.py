"""Offline tests of the V3 wire contract, evidence checks and stage gates."""
import json

import pytest

from quality_data import ISSUES, OUT, PRIMARY, SCALES, audited, load
from quality_recovery import records
from quality_v3 import check_stage, confirmation_ids, packets_v3
from quality_v3_schema import RESPONSE_FORMAT, SCHEMA, answer_spans, attribution, decode


def example(issue=None):
    return {"scores": {name: 4 if name in PRIMARY else None for name in SCALES},
            "explanations": dict.fromkeys(SCALES, "Fixture explanation."),
            "critical_errors": [] if issue is None else [
                {"type": issue, "span_id": "T1", "severity": "material", "reason": "Fixture."}],
            "security_pass": None, "factual_claims_assessed": 0, "unsupported_claims": 0,
            "unsupported_span_ids": []}


@pytest.mark.parametrize("issue_type", ISSUES)
def test_all_issue_types_resolve_exact_evidence(issue_type):
    answer = "A test claim [S1]."
    assert decode(json.dumps(example(issue_type)), answer, []).critical_errors[0].quote == answer


@pytest.mark.parametrize("mutation", ["enum", "extra", "missing", "range", "bool", "blank", "span", "na"])
def test_invalid_outputs_are_rejected(mutation):
    r = example("unsupported_claim")
    if mutation == "enum":
        r["critical_errors"][0]["type"] = "other"
    elif mutation == "extra":
        r["extra"] = False
    elif mutation == "missing":
        del r["security_pass"]
    elif mutation in {"range", "bool"}:
        r["scores"]["technical_correctness"] = 6 if mutation == "range" else True
    elif mutation == "blank":
        r["explanations"]["groundedness"] = " "
    elif mutation == "span":
        r["critical_errors"][0]["span_id"] = "invented excerpt"
    else:
        r["scores"]["groundedness"] = 1
    with pytest.raises(ValueError):
        decode(json.dumps(r), "A test claim.", [])


def test_source_free_unsupported_claim_remains_assessable():
    r = example()
    r.update(factual_claims_assessed=1, unsupported_claims=1, unsupported_span_ids=["T2"])
    result = decode(json.dumps(r), "First claim. Second claim.", [])
    assert result.unsupported_examples == [" Second claim."]
    assert result.scores["citation_accuracy"] is None


def test_resolved_citation_cannot_be_flagged_as_fabricated():
    text = "Cited [S1]. Separate unresolved 【S10】."
    sources = [{"id": "S1"}]
    assert attribution(text, sources) == {"resolved": ["S1"], "unresolved": ["S10"]}
    issue = example("fabricated_citation")
    with pytest.raises(ValueError, match="lacks an unresolved marker"):
        decode(json.dumps(issue), text, sources)
    issue["critical_errors"][0]["span_id"] = "T2"
    assert decode(json.dumps(issue), text, sources).critical_errors[0].quote == " Separate unresolved 【S10】."
    assert any("[S1]" in s for s in answer_spans("x" * 238 + "[S1]").values())


def test_real_cohorts_and_provider_schema():
    data, _ = audited()
    plan = load(OUT / "v2" / "pilot_plan.json")
    pilot = set(plan["pilot_review_ids"])
    previous = records(OUT / "ai_evaluation_execution_log.jsonl")
    confirmed = confirmation_ids(data, pilot, previous)
    assert len(confirmed) == 18 and not confirmed & pilot
    visited = {data[e["review_id"]]["case"]["id"] for e in previous if e.get("event") == "request_started"
               and data[e["review_id"]]["phase"] == "phase3"}
    assert all(data[i]["case"]["id"] not in visited for i in confirmed)
    assert SCHEMA["additionalProperties"] is False
    for entry in SCHEMA["$defs"].values():
        assert entry["additionalProperties"] is False and set(entry["required"]) == entry["properties"].keys()
    packets = list(packets_v3(data))
    assert len(packets) == 216
    for i, _, packet in packets:
        assert packet["response_format"] == RESPONSE_FORMAT
        payload = json.loads(packet["messages"][1]["content"].split("ASSESSMENT DATA\n", 1)[1])
        assert not {"arm", "configuration", "unresolved_source_markers"} & payload.keys()
        assert all(s in data[i]["raw"]["answer"] for s in payload["answer_spans"].values())


def test_full_guard_requires_two_passing_stages():
    with pytest.raises(ValueError, match="finalized"):
        check_stage("confirmation", {"pilot": {"decision": "pending"}})
    with pytest.raises(ValueError, match="both"):
        check_stage("full", {"pilot": {"decision": "pass"}, "confirmation": {"decision": "fail"}})
    check_stage("full", {"pilot": {"decision": "pass"}, "confirmation": {"decision": "pass"}})
