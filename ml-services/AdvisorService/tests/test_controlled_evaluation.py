import csv
import json
from argparse import Namespace

import httpx
import pytest

from advisor.eval import controlled


def test_comparison_cohort_uses_only_applicable_development_cases():
    questions = controlled.cohort(None)
    assert len(questions) == 47
    assert all(q["split"] == "development" and not q["required_tools"] and not q["profile"] for q in questions)
    with pytest.raises(ValueError, match="outside the applicable development cohort"):
        controlled.cohort(["E004"])


async def test_rate_limit_is_journaled_and_extends_pacing(tmp_path):
    path = tmp_path / "requests.jsonl"
    pacer = controlled.PacedTransport(5, path)
    await pacer.transport.aclose()
    pacer.transport = httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "1"}))
    pacer.attempt_id = "E001-A-1"
    response = await pacer.handle_async_request(httpx.Request(
        "POST", "https://provider.example/model", json={"generationConfig": {"temperature": 0.2, "maxOutputTokens": 900}}
    ))
    assert response.status_code == 429
    assert pacer.interval == 6.25
    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["attempt_id"] == pacer.attempt_id
    assert row["http_status"] == 429 and row["rate_limit_backoff_s"] == 65
    assert row["temperature"] == 0.2 and row["max_output_tokens"] == 900


async def test_comparison_keeps_failed_attempt_and_blinds_review_export(tmp_path, monkeypatch):
    for key, value in {
        "SERVICE_SECRET": "isolated-fake-service", "ADMIN_KEY": "isolated-fake-admin",
        "ADVISOR_USE_FAKES": "1", "DATA_DIR": ":memory:", "QDRANT_URL": "",
        "KNOWLEDGE_DIR": "knowledge_base", "CURRICULUM_PATH": "curriculum/curriculum.yaml",
        "GLOSSARY_PATH": "data/skills_glossary.txt",
    }.items():
        monkeypatch.setenv(key, value)
    original = controlled.attempt

    async def fail_one_initial_attempt(app, q, arm, provider, pacer, number, secrets):
        row = await original(app, q, arm, provider, pacer, number, secrets)
        if arm == "B" and number == 1:
            row.update(passed=False, answer="", fails=["scripted failure"])
        return row

    monkeypatch.setattr(controlled, "attempt", fail_one_initial_attempt)
    out = tmp_path / "comparison"
    result = await controlled.run(Namespace(
        as_of="2026-12-06T12:00:00Z", interval=0, retries=1, ids=["E001"], output=out,
        provider="gemini-flash-lite", model="gemini-2.5-flash-lite", model_version="001",
    ))
    assert result["B"]["first_attempt_success"] == 0
    assert result["B"]["retry_assisted_success"] == 1
    assert result["B"]["final_success"] == 1
    attempts = [json.loads(line) for line in (out / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [a["attempt_id"] for a in attempts] == ["E001-C-1", "E001-A-1", "E001-B-1", "E001-B-2"]
    assert attempts[2]["fails"] == ["scripted failure"]
    assert attempts[1]["retrieved_evidence"] == []
    assert attempts[3]["retrieved_evidence"][0]["excerpt"]
    with (out / "human_review.csv").open(encoding="utf-8-sig", newline="") as stream:
        reviewer_rows = list(csv.DictReader(stream))
    evidence = json.loads((out / "review_evidence.json").read_text(encoding="utf-8"))
    assert len(reviewer_rows) == 3
    assert all("arm" not in row and "provider" not in row for row in reviewer_rows)
    assert {row["review_id"] for row in reviewer_rows} == evidence.keys()
