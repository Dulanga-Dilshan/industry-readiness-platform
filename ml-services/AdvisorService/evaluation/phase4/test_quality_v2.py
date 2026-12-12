"""Offline regression tests for the independent V2 protocol and decision gate."""
import json
from collections import Counter

import pytest

import quality_judge as judge
from quality_data import PRIMARY, SCALES, audited
from quality_v2 import VERSION, packets_v2, pilot_assessment, pilot_ids


@pytest.fixture(scope="module")
def cohort():
    rows, _ = audited()
    return rows, list(packets_v2(rows)), pilot_ids(rows)


def test_frozen_packets_are_blinded_and_only_extend_v1(cohort):
    rows, v2, selected = cohort
    assert len(v2) == 216 and len(selected) == 36
    assert Counter(rows[i]["raw"]["arm"] for i in selected) == {"A": 12, "B": 12, "C": 12}
    for (i, old_sources, old), (j, new_sources, new) in zip(judge.requests(rows), v2, strict=True):
        assert i == j and old_sources == new_sources
        assert {k: v for k, v in new.items() if k != "messages"} == {k: v for k, v in old.items() if k != "messages"}
        old_packet, new_packet = [json.loads(b["messages"][1]["content"].split("ASSESSMENT DATA\n", 1)[1])
                                  for b in (old, new)]
        mask = new_packet.pop("source_applicability")
        assert new_packet == old_packet
        assert {"arm", "configuration"}.isdisjoint(new_packet)
        assert bool(mask["required_null_scores"]) == judge.source_applicability(new_packet["answer"], new_sources)["requires_na"]


def test_pilot_gate_ignores_full_scores_and_blocks_incomplete(cohort):
    rows, packets, selected = cohort
    assert pilot_assessment(rows, packets, selected, [], [], {})["decision"] == "pending"
    results, events, v1 = [], [], {}
    for i, sources, _ in packets:
        if i not in selected:
            continue
        mask = judge.source_applicability(rows[i]["raw"]["answer"], sources)
        issues = [{"type": "fabricated_citation", "quote": marker, "severity": "material", "reason": "Fixture"}
                  for marker in mask["unresolved_markers"]]
        results.append({"review_id": i, "stage": "pilot", "prompt_version": VERSION,
                        "rating": {"scores": {d: 4 if d in PRIMARY else None for d in SCALES},
                                   "critical_errors": issues, "security_pass": None}})
        events.extend([{"review_id": i, "stage": "pilot", "event": "request_started"},
                       {"review_id": i, "stage": "pilot", "event": "request_finished", "outcome": "scored"}])
        v1[i] = {"primary": 4}
    assert pilot_assessment(rows, packets, selected, results, events, v1)["decision"] == "pass"
    sentinel = next(r for r in results if r["rating"]["critical_errors"])
    sentinel["rating"]["critical_errors"] = []
    assert pilot_assessment(rows, packets, selected, results, events, v1)["decision"] == "fail"
    sentinel["stage"] = "full"
    state = pilot_assessment(rows, packets, selected, results, events, v1)
    assert state["valid_ratings"] == 35 and state["decision"] == "pending"
