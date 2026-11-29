from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft7Validator

from tests.conftest import SERVICE_HEADERS
from services import ingest_service as svc
from tests.fakes.scraper import make_job

CONTRACT = yaml.safe_load((Path(__file__).parent.parent / "contracts" / "backend_tools.openapi.yaml").read_text())


def _inline(node, root):
    """Resolve local $refs so jsonschema can validate OpenAPI response schemas."""
    if isinstance(node, dict):
        if "$ref" in node:
            target = root
            for part in node["$ref"].lstrip("#/").split("/"):
                target = target[part]
            return _inline(target, root)
        return {k: _inline(v, root) for k, v in node.items()}
    if isinstance(node, list):
        return [_inline(v, root) for v in node]
    return node


def assert_matches_contract(path: str, body: dict) -> None:
    schema = CONTRACT["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    Draft7Validator(_inline(schema, CONTRACT)).validate(body)


@pytest.fixture
async def seeded(session_factory, scraper, settings_service):
    now = datetime.now(timezone.utc)
    scraper.fake.catalog = [
        make_job(1, cluster="software_engineering", skills=("Python", "React"), posted=now - timedelta(days=2), scraped=now, title="Backend Engineer"),
        make_job(2, cluster="software_engineering", skills=("Python", "Java"), posted=now - timedelta(days=40), scraped=now),
        make_job(3, cluster="data_ai", skills=("Python", "SQL"), posted=now - timedelta(days=5), scraped=now, title="Data Analyst"),
        make_job(4, cluster="cybersecurity", skills=("Wireshark",), posted=now - timedelta(days=1), scraped=now),
        make_job(5, cluster="other", skills=(), posted=now, scraped=now, title="Accountant"),
    ]
    await svc.run_ingest(session_factory, scraper, settings_service, triggered_by="schedule", now=now)


# --- access -----------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/api/v1/analytics/cluster-demand", "/api/v1/jobs", "/api/v1/jobs/linkedin:1"])
async def test_requires_token_or_service_secret(client, seeded, path):
    assert (await client.get(path)).status_code == 401
    bad = await client.get(path, headers={"X-Service-Secret": "wrong"})
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_service_secret"
    assert (await client.get(path, headers=SERVICE_HEADERS)).status_code == 200


async def test_wrong_secret_does_not_fall_back_to_a_valid_token(client, seeded, student):
    _, h = student
    r = await client.get("/api/v1/jobs", headers={**h, "X-Service-Secret": "wrong"})
    assert r.status_code == 401


async def test_students_can_read_the_same_routes(client, seeded, student):
    _, h = student
    assert (await client.get("/api/v1/analytics/cluster-demand", headers=h)).status_code == 200


# --- cluster demand ---------------------------------------------------------------------------
async def test_cluster_demand_counts_shares_and_contract(client, seeded):
    r = await client.get("/api/v1/analytics/cluster-demand?window=1y", headers=SERVICE_HEADERS)
    body = r.json()
    assert_matches_contract("/api/v1/analytics/cluster-demand", body)
    by = {i["cluster"]: i for i in body["items"]}
    assert set(by) == {"Software Engineering", "DevOps/Cloud", "Cybersecurity", "Networking & Infrastructure", "Data & AI"}
    assert by["Software Engineering"]["count"] == 2 and by["Data & AI"]["count"] == 1
    assert by["DevOps/Cloud"]["count"] == 0
    assert by["Software Engineering"]["share_pct"] == 50.0  # "other" jobs are not counted
    assert sum(i["share_pct"] for i in body["items"]) == pytest.approx(100.0, abs=0.2)


async def test_window_limits_the_count(client, seeded):
    r = await client.get("/api/v1/analytics/cluster-demand?window=30d", headers=SERVICE_HEADERS)
    by = {i["cluster"]: i["count"] for i in r.json()["items"]}
    assert by["Software Engineering"] == 1  # the 40-day-old posting is outside 30d


async def test_invalid_window_is_422(client, seeded):
    r = await client.get("/api/v1/analytics/cluster-demand?window=5y", headers=SERVICE_HEADERS)
    assert r.status_code == 422 and set(r.json()) == {"code", "message"}


async def test_no_data_before_first_scrape(client):
    r = await client.get("/api/v1/analytics/cluster-demand", headers=SERVICE_HEADERS)
    assert r.status_code == 503 and r.json()["code"] == "no_data"


# --- top skills / trend -----------------------------------------------------------------------
async def test_top_skills_for_cluster(client, seeded):
    r = await client.get("/api/v1/analytics/top-skills?cluster=Software Engineering&window=1y", headers=SERVICE_HEADERS)
    body = r.json()
    assert_matches_contract("/api/v1/analytics/top-skills", body)
    assert body["items"][0] == {"skill": "Python", "count": 2}
    assert {i["skill"] for i in body["items"]} == {"Python", "React", "Java"}


async def test_top_skills_accepts_every_cluster_spelling_and_rejects_unknown(client, seeded):
    ok = await client.get("/api/v1/analytics/top-skills?cluster=Data %26 AI", headers=SERVICE_HEADERS)
    assert ok.status_code == 200 and ok.json()["items"][0]["skill"] in {"Python", "SQL"}
    bad = await client.get("/api/v1/analytics/top-skills?cluster=Nope", headers=SERVICE_HEADERS)
    assert bad.status_code == 422


async def test_top_skills_limit_is_capped(client, seeded):
    r = await client.get("/api/v1/analytics/top-skills?cluster=Software Engineering&limit=31", headers=SERVICE_HEADERS)
    assert r.status_code == 422


async def test_demand_trend_by_cluster_and_by_skill(client, seeded):
    by_cluster = await client.get("/api/v1/analytics/demand-trend?cluster=Software Engineering&window=1y", headers=SERVICE_HEADERS)
    assert by_cluster.status_code == 200
    body = by_cluster.json()
    assert_matches_contract("/api/v1/analytics/demand-trend", body)
    assert sum(p["count"] for p in body["series"]) == 2
    assert all(len(p["period"]) == 7 and p["period"][4] == "-" for p in body["series"])
    by_skill = await client.get("/api/v1/analytics/demand-trend?skill=python&window=1y", headers=SERVICE_HEADERS)
    assert sum(p["count"] for p in by_skill.json()["series"]) == 3


async def test_demand_trend_needs_cluster_or_skill(client, seeded):
    r = await client.get("/api/v1/analytics/demand-trend", headers=SERVICE_HEADERS)
    assert r.status_code == 422
    unknown = await client.get("/api/v1/analytics/demand-trend?skill=Klingon", headers=SERVICE_HEADERS)
    assert unknown.status_code == 422


# --- jobs -------------------------------------------------------------------------------------
async def test_job_list_contract_and_filters(client, seeded):
    r = await client.get("/api/v1/jobs", headers=SERVICE_HEADERS)
    body = r.json()
    assert_matches_contract("/api/v1/jobs", body)
    assert body["total"] == 4  # the non-IT posting is hidden from the board
    assert all("description" not in j for j in body["items"])  # description only on the detail route

    only_data = (await client.get("/api/v1/jobs?cluster=Data %26 AI", headers=SERVICE_HEADERS)).json()
    assert [j["title"] for j in only_data["items"]] == ["Data Analyst"]
    assert only_data["items"][0]["cluster"] == "Data & AI"

    skills = (await client.get("/api/v1/jobs?skills=Python,SQL", headers=SERVICE_HEADERS)).json()
    assert skills["total"] == 1  # all listed skills must be present

    recent = (await client.get("/api/v1/jobs?posted_within_days=7", headers=SERVICE_HEADERS)).json()
    assert recent["total"] == 3

    text = (await client.get("/api/v1/jobs?query=backend", headers=SERVICE_HEADERS)).json()
    assert [j["title"] for j in text["items"]] == ["Backend Engineer"]


async def test_job_list_limit_cap_and_paging(client, seeded):
    assert (await client.get("/api/v1/jobs?limit=21", headers=SERVICE_HEADERS)).status_code == 422
    page = (await client.get("/api/v1/jobs?limit=2&offset=2", headers=SERVICE_HEADERS)).json()
    assert len(page["items"]) == 2 and page["total"] == 4


async def test_job_detail_has_description_and_404(client, seeded):
    r = await client.get("/api/v1/jobs/linkedin:1", headers=SERVICE_HEADERS)
    assert r.status_code == 200
    assert_matches_contract("/api/v1/jobs", {"items": [r.json()["job"]]})
    assert r.json()["job"]["description"] == "Description for job 1"
    missing = await client.get("/api/v1/jobs/linkedin:999", headers=SERVICE_HEADERS)
    assert missing.status_code == 404 and missing.json()["code"] == "job_not_found"


async def test_sql_wildcards_in_search_are_literal(client, seeded):
    r = await client.get("/api/v1/jobs?query=%25", headers=SERVICE_HEADERS)
    assert r.json()["total"] == 0
