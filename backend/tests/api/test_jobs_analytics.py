from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest
import grpc
import yaml
from jsonschema import Draft7Validator
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from tests.conftest import SERVICE_HEADERS
from services import ingest_service as svc
from services import cv_service
from proto import advisor_pb2 as pb
from proto import advisor_pb2_grpc as pbg
from services.grpc.market_server import MarketDataServicer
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
@pytest.mark.parametrize("path", [
    "/api/v1/analytics/cluster-demand", "/api/v1/analytics/top-skills",
    "/api/v1/analytics/demand-trend?skill=Python", "/api/v1/jobs", "/api/v1/jobs/linkedin:1",
])
async def test_market_and_jobs_are_public(client, seeded, path):
    assert (await client.get(path)).status_code == 200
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


async def test_job_filter_resolves_alias_without_matching_related_skills(client, seeded):
    match = await client.get("/api/v1/jobs", params={"skills": "React.js"})
    related = await client.get("/api/v1/jobs", params={"skills": "ReactNative"})
    assert match.status_code == related.status_code == 200
    assert [job["skills"] for job in match.json()["items"]] == [["Python", "React"]]
    assert related.json()["items"] == []


async def test_compare_cv_sends_posting_and_optional_profile_over_grpc(client, seeded, student, advisor):
    _, headers = student
    url = "/api/v1/advisor/compare-cv"
    body = {"job_key": "linkedin:1", "cv_text": "Python and React projects"}
    assert (await client.post(url, json=body)).status_code == 401
    response = await client.post(url, json=body, headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "overall_score": 72, "missing": ["SQL"], "changes": ["Clarify your project role"],
        "suggestions": ["Build a SQL project"],
    }
    sent = advisor.fake.comparisons[-1]
    assert sent.job_description == "Description for job 1" and sent.cv_text == body["cv_text"]
    assert not sent.HasField("profile")
    await client.put("/api/v1/me/profile", json={"goals": ["Work on backend systems"]}, headers=headers)
    assert (await client.post(url, json=body, headers=headers)).status_code == 200
    assert list(advisor.fake.comparisons[-1].profile.goals) == ["Work on backend systems"]
    assert advisor.fake.asks == []


async def test_compare_saved_pdf_is_owner_only(client, seeded, student, make_user, advisor, monkeypatch):
    _, owner = student
    _, other = await make_user("other-cv@example.com")
    objects = {}
    monkeypatch.setattr(cv_service, "_put_object", objects.__setitem__)
    monkeypatch.setattr(cv_service, "_get_object", objects.__getitem__)

    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })}),
    })
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 12 Tf 10 100 Td (Python developer) Tj ET")
    page.replace_contents(contents)
    pdf = BytesIO()
    writer.write(pdf)
    uploaded = await client.post("/api/v1/me/cvs", content=pdf.getvalue(), headers={
        **owner, "content-type": "application/pdf", "x-cv-filename": "cv.pdf",
    })
    assert uploaded.status_code == 201
    body = {"job_key": "linkedin:1", "cv_id": uploaded.json()["id"]}
    assert (await client.post("/api/v1/advisor/compare-cv", json=body, headers=other)).status_code == 404
    assert advisor.fake.comparisons == []
    assert (await client.post("/api/v1/advisor/compare-cv", json=body, headers=owner)).status_code == 200
    assert advisor.fake.comparisons[-1].cv_text == "Python developer"


async def test_market_grpc_requires_secret_and_returns_market_data(seeded, session_factory):
    server = grpc.aio.server()
    pbg.add_MarketDataServiceServicer_to_server(MarketDataServicer(session_factory, "secret"), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pbg.MarketDataServiceStub(channel)
            request = pb.MarketDataRequest(tool="get_job", key="linkedin:1")
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.Read(request)
            assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED
            result = await stub.Read(request, metadata=(("x-service-secret", "secret"),))
            assert '"title":"Backend Engineer"' in result.data_json
            alias_filter = pb.MarketDataRequest(tool="search_jobs", skills="React.js")
            result = await stub.Read(alias_filter, metadata=(("x-service-secret", "secret"),))
            assert '"skills":["Python","React"]' in result.data_json
    finally:
        await server.stop(None)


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
