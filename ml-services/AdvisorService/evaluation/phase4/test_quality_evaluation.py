"""Offline tests. Fixtures here are synthetic and never exported as research scores."""
import json
import math
from collections import Counter

import pytest

from quality_analysis import agreement_pair, average_rank, bootstrap, friedman, holm, summary, wilcoxon
from quality_data import PRIMARY, SCALES, audited, subset
from quality_judge import requests, validate
from quality_report import rejection_summary


def example():
    return {"scores": {d: (4 if d in PRIMARY else None) for d in SCALES},
            "explanations": {d: "Example test rationale." for d in SCALES},
            "critical_errors": [], "security_pass": None, "factual_claims_assessed": 0,
            "unsupported_claims": 0, "unsupported_examples": []}


def test_scoring_schema_rejects_unwarranted_citation_scores_and_quotes():
    good = example()
    assert validate(json.dumps(good), "A test response.", []).scores["technical_correctness"] == 4
    good["scores"]["citation_accuracy"] = 5
    with pytest.raises(ValueError, match="source-specific"):
        validate(json.dumps(good), "A test response.", [])
    good["scores"]["citation_accuracy"] = None
    good["critical_errors"] = [{"type": "critical_technical_error", "severity": "critical",
                                "quote": "Not quoted", "reason": "Test."}]
    with pytest.raises(ValueError, match="does not occur"):
        validate(json.dumps(good), "A test response.", [])


def test_no_score_imputation_and_strict_range():
    value = example()
    value["scores"]["practical_usefulness"] = None
    with pytest.raises(ValueError, match="invalid scores"):
        validate(json.dumps(value), "test", [])
    assert summary([None, 2, 4], 4) == {"eligible_n": 4, "n": 2, "missing_n": 2,
                                        "mean": 3, "median": 3, "sd": math.sqrt(2)}
    assert summary([None], 1)["mean"] is None


def test_paired_statistics_reference_cases():
    assert average_rank([3, 1, 1, 7]) == [3, 1.5, 1.5, 4]
    assert wilcoxon([1, 2, 3, 4]) == (0, .125, 1, 4)
    assert wilcoxon([1, -1, 2, 0]) == (1.5, .75, .5, 3)
    assert wilcoxon([0, 0]) == (0, 1, 0, 0)
    assert wilcoxon([2])[1] is None
    assert holm({"ab": .01, "ac": .02, "bc": .4}) == {"ab": .03, "ac": .04, "bc": .4}
    assert friedman([[1, 2, 3]] * 12)[0] == 24
    assert friedman([[1, 1, 1]] * 12) == (0, 1)
    assert bootstrap([2, 2, 2]) == (2, 2)


def test_agreement_is_undefined_for_constant_kappa_or_no_pairs():
    assert agreement_pair([]) is None
    assert agreement_pair([(1, 1), (1, 1)])["weighted_kappa"] is None
    r = agreement_pair([(1, 1), (3, 3), (5, 5)])
    assert r["spearman"] == r["weighted_kappa"] == r["exact"] == 1
    assert agreement_pair([(0, 1), (1, 1)], binary=True)["within_one"] is None


def test_archive_mapping_packets_and_sampling():
    rows, meta = audited()
    assert len(rows) == 216 and meta["dataset_counts"]["reserved"] == 25
    pick = subset(rows)
    assert len(pick) == 48
    paired = Counter(rows[rid]["case"]["id"] for rid in pick if rows[rid]["phase"] == "phase3")
    assert len(paired) == 12 and set(paired.values()) == {3}
    packets = list(requests(rows))
    assert len(packets) == 216
    assert all("configuration" not in json.loads(body["messages"][1]["content"].split("ASSESSMENT DATA\n")[1])
               for _, _, body in packets)


def test_rejection_summary_separates_diagnostics_and_quota():
    mappings = {arm: {"phase": "phase3", "configuration": arm} for arm in "AB"}
    returned = [("scored", None), ("invalid_response", "source-specific dimensions are NA without evidence or attribution"),
                ("invalid_response", [{"path": ["explanations"], "type": "string_type"}]),
                ("invalid_response", None), ("400_provider_json_validation", None), ("429_daily_quota", None)]
    events = [{"event": "request_finished", "review_id": "A", "outcome": result, "diagnostic": diagnostic}
              for result, diagnostic in returned]
    a, b = rejection_summary(events, mappings)
    assert (a["finished_attempts"], a["rejected_attempts"], a["judge_returns"], a["rejection_rate"]) == (6, 4, 5, .8)
    assert a["source_applicability"] == a["schema_validation"] == a["local_rejection_without_detail"] == 1
    assert a["provider_json_rejection"] == a["rate_limited"] == 1
    assert b["rejection_rate"] is None
