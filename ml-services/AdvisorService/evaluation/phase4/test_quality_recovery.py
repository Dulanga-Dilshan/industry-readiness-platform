"""Phase 4 evaluation tests using local fixtures and a fake provider."""
import argparse
import hashlib
import json

import httpx
import pytest

import quality_analysis
import quality_judge as judge
from quality_applicability_v2 import preview_packet
from quality_data import PRIMARY, SCALES
from quality_recovery import evaluation_lock, journal, reconcile, records, recovery_ids, verify_prefixes


def rating():
    return {"scores": {d: 4 if d in PRIMARY else None for d in SCALES},
            "explanations": {d: "Fixture explanation." for d in SCALES}, "critical_errors": [],
            "security_pass": None, "factual_claims_assessed": 0, "unsupported_claims": 0,
            "unsupported_examples": []}


def event(rid, attempt, name, **fields):
    return {"review_id": rid, "attempt": attempt, "event": name, **fields}


def test_attribution_and_reference_only_applicability():
    assert judge.source_applicability("An answer.", [])["requires_na"]
    assert not judge.source_applicability("An answer.", [{"id": "S1"}])["requires_na"]
    assert judge.source_applicability("Claim [S90].", [])["unresolved_markers"] == ["S90"]
    assert not judge.source_applicability("Claim 【S1】.", [{"id": "S1"}])["unresolved_markers"]
    source_free = {"answer": "An answer.", "answer_evidence": [], "independent_reference_only": ["Gold reference"]}
    proposed = preview_packet(source_free)
    assert proposed["source_applicability"]["required_null_scores"] == list(judge.SOURCE_DIMENSIONS)
    assert "source_applicability" not in source_free
    response = rating()
    response["scores"]["citation_accuracy"] = 1
    with pytest.raises(ValueError, match="source-specific"):
        judge.validate(json.dumps(response), source_free["answer"], [])
    assert judge.validate(json.dumps(response), "Claim [S90].", []).scores["citation_accuracy"] == 1


def test_unsupported_claims_remain_assessable_without_sources():
    response = rating()
    response.update(factual_claims_assessed=1, unsupported_claims=1, unsupported_examples=["invented position"])
    assert judge.validate(json.dumps(response), "An invented position.", []).unsupported_claims == 1
    with pytest.raises(ValueError, match="does not occur"):
        judge.validate(json.dumps(response), "Different text.", [])


@pytest.mark.parametrize("invalid", ["{", "{}", '{"scores":[]}', "null"])
def test_malformed_and_incomplete_ratings(invalid):
    with pytest.raises(ValueError):
        judge.validate(invalid, "An answer.", [])


def test_out_of_range_rating():
    response = rating()
    response["scores"]["relevance"] = 6
    with pytest.raises(ValueError, match="invalid scores"):
        judge.validate(json.dumps(response), "An answer.", [])


def test_provider_classification_and_retry_after():
    response = httpx.Response(429, json={"error": {"message": "on tokens per day (TPD)"}},
                              headers={"Retry-After": "495"})
    assert judge.classify(response) == ("429_daily_quota", True, 495, None)
    assert judge.classify(httpx.Response(429, text="upstream gateway")) == ("429", False, None, None)
    assert judge.classify(httpx.Response(400, text="plain text"))[:2] == ("400", True)
    assert judge.classify(httpx.Response(503, text="plain text"))[:2] == ("503", False)
    assert judge.classify(httpx.Response(401, text="plain text"))[:2] == ("401", True)
    response = httpx.Response(400, json={"error": {"code": "json_validate_failed", "failed_generation": "bad"}})
    assert judge.classify(response) == ("400_provider_json_validation", False, None, "bad")


def test_recovery_quarantines_fragment_and_keeps_complete_last_record(tmp_path):
    log = tmp_path / "log.jsonl"
    head = b'{"event":"fixture"}\r\n'
    log.write_bytes(head + b'{"bad":')
    with pytest.raises(ValueError, match="explicit local recovery"):
        records(log)
    with evaluation_lock(tmp_path) as private:
        assert records(log, private, log) == [{"event": "fixture"}]
        assert log.read_bytes().startswith(head)
        assert next(private.glob("*.fragment")).read_bytes() == b'{"bad":'
        with log.open("ab") as handle:
            handle.write(b'{"event":"complete"}')
        recovered = records(log, private, log)
        assert recovered[-1]["event"] == "complete"
    assert records(log)[-1]["action"] == "record_terminated"


def test_duplicate_protection_and_interrupted_checkpoint():
    results = [{"review_id": "a", "attempt": 1}]
    events = [event("a", 1, "request_started"), event("b", 1, "request_started")]
    completed, counts, recovered = reconcile(results, events, {"a", "b"})
    assert set(completed) == {"a"} and counts == {"a": 1, "b": 1}
    assert [r["outcome"] for r in recovered] == ["scored", "interrupted"]
    assert not reconcile(results, events + recovered, {"a", "b"})[2]
    with pytest.raises(ValueError, match="duplicate"):
        reconcile(results * 2, events, {"a", "b"})
    with pytest.raises(ValueError, match="duplicate"):
        reconcile([], events + [events[0]], {"a", "b"})


def test_lock_and_authorized_retry_limit(tmp_path):
    with evaluation_lock(tmp_path):
        with pytest.raises(ValueError, match="checkpoint lock"), evaluation_lock(tmp_path):
            pytest.fail("duplicate writer acquired the lock")
    _, counts, _ = reconcile([], [event("a", n, "request_started") for n in range(1, 4)], {"a", "b"})
    grant = tmp_path / "grant.json"
    grant.write_text(json.dumps({"evaluator_manifest_sha256": "frozen", "review_ids": ["a"],
                                 "authorization_reference": "fixture approval"}))
    assert recovery_ids(grant, "frozen", counts, {}, 3) == {"a"}
    with pytest.raises(ValueError, match="frozen manifest"):
        recovery_ids(grant, "changed", counts, {}, 3)


def test_checkpoint_prefix_guards_historical_bytes(tmp_path):
    path = tmp_path / "events.jsonl"
    journal(path, {"event": "initial"})
    initial = path.read_bytes()
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps({"journals": {path.name: {
        "records": 1, "sha256": hashlib.sha256(initial).hexdigest()}}}))
    journal(path, {"event": "appended"})
    assert verify_prefixes(tmp_path, snapshot)
    path.write_bytes(initial.replace(b"initial", b"changed"))
    with pytest.raises(ValueError, match="changed its checkpoint"):
        verify_prefixes(tmp_path, snapshot)


def test_live_loop_resumes_paces_rejects_and_stops_at_daily_quota(tmp_path, monkeypatch):
    rows = {i: {"raw": {"answer": "An answer."}} for i in "abcd"}
    monkeypatch.setattr(judge, "OUT", tmp_path)
    monkeypatch.setattr(judge, "audited", lambda: (rows, {}))
    packets = [(i, [], {"messages": [{}, {"content": i}]}) for i in rows]
    monkeypatch.setattr(judge, "requests", lambda _: iter(packets))
    monkeypatch.setattr(judge, "emit", lambda *_: None)
    monkeypatch.setenv("GROQ_API_KEY", "fixture-secret")
    (tmp_path / "ANSWER_QUALITY_RUBRIC.md").write_text("Fixture rubric")
    log = tmp_path / "ai_evaluation_execution_log.jsonl"
    results = tmp_path / "ai_evaluation_results.jsonl"
    journal(log, event("a", 1, "request_started"))
    journal(results, {"review_id": "a", "attempt": 1, "model": judge.MODEL,
                      "prompt_version": judge.PROMPT_VERSION, "rating": rating()})
    for n in range(1, 4):
        journal(log, event("b", n, "request_started"))
        journal(log, event("b", n, "request_finished", outcome="invalid_response"))
    calls, clock = [], [0.0]
    monkeypatch.setattr(judge.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(judge.time, "sleep", lambda duration: clock.__setitem__(0, clock[0] + duration))
    returns = iter([
        httpx.Response(503),
        httpx.Response(200, json={"model": judge.MODEL, "choices": [{"message": {"content": "invalid fixture-secret"}}]}),
        httpx.Response(429, json={"error": {"message": "requests per day"}}, headers={"Retry-After": "120"}),
    ])

    def fake_post(request):
        calls.append((json.loads(request.content)["messages"][1]["content"], clock[0]))
        return next(returns)

    client = httpx.Client(transport=httpx.MockTransport(fake_post))
    monkeypatch.setattr(judge.httpx, "Client", lambda **_: client)
    args = argparse.Namespace(repair_checkpoint=True, free_account_confirmed=False,
                              recovery_authorization=None, interval=1.5, max_minutes=10)
    judge.execute(args)
    args.repair_checkpoint, args.free_account_confirmed = False, True
    judge.execute(args)
    assert calls == [("c", 0), ("d", 5), ("c", 6.5)]
    assert len(records(results)) == 1
    assert records(log)[-1]["outcome"] == "429_daily_quota"
    saved = (tmp_path / ".phase4-private" / "rejected_outputs.jsonl").read_text()
    assert "[redacted]" in saved and "fixture-secret" not in saved
    judge.execute(args)
    assert len(calls) == 3


def test_analysis_requires_full_validation_before_aggregation(tmp_path, monkeypatch):
    data = {"a": {"raw": {"answer": "An answer."}}}
    monkeypatch.setattr(quality_analysis, "requests", lambda _: iter([("a", [], {})]))
    path = tmp_path / "ratings.jsonl"
    payload = rating()
    row = {"review_id": "a", "model": judge.MODEL, "prompt_version": judge.PROMPT_VERSION, "rating": payload}
    journal(path, row)
    assert quality_analysis.audit_scores(path, data)["a"]["primary"] == 4
    payload["scores"]["groundedness"] = 2
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="source-specific"):
        quality_analysis.audit_scores(path, data)
