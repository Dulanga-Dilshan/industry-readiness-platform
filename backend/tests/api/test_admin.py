import pytest
from sqlalchemy import select

from models.audit import AuditLog
from tests.conftest import SERVICE_HEADERS

ADMIN_GETS = ["/api/v1/admin/overview", "/api/v1/admin/settings", "/api/v1/admin/ingest/runs", "/api/v1/admin/audit",
              "/api/v1/admin/advisor/status", "/api/v1/admin/advisor/model",
              "/api/v1/admin/advisor/providers", "/api/v1/admin/advisor/usage"]


@pytest.mark.parametrize("path", ADMIN_GETS)
async def test_admin_routes_need_the_admin_role(client, student, admin, path):
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers=SERVICE_HEADERS)).status_code == 401
    _, student_h = student
    forbidden = await client.get(path, headers=student_h)
    assert forbidden.status_code == 403 and forbidden.json()["code"] == "forbidden"
    _, admin_h = admin
    assert (await client.get(path, headers=admin_h)).status_code == 200


async def audit_rows(session_factory):
    async with session_factory() as s:
        return (await s.execute(select(AuditLog).order_by(AuditLog.id))).scalars().all()


async def test_settings_defaults_update_and_audit(client, admin, session_factory):
    admin_id, h = admin
    got = (await client.get("/api/v1/admin/settings", headers=h)).json()
    assert got["settings"]["scrape_interval_hours"] == 24 and got["settings"]["max_jobs"] == 1000
    r = await client.put("/api/v1/admin/settings", headers=h,
                         json={"settings": {"scrape_interval_hours": 12, "max_jobs": 500}})
    assert r.status_code == 200 and r.json()["settings"]["scrape_interval_hours"] == 12
    assert (await client.get("/api/v1/admin/settings", headers=h)).json()["settings"]["max_jobs"] == 500
    rows = await audit_rows(session_factory)
    assert len(rows) == 1 and rows[0].user_id == admin_id and rows[0].action == "settings.update"
    assert rows[0].before["scrape_interval_hours"] == 24 and rows[0].after["scrape_interval_hours"] == 12


@pytest.mark.parametrize("settings", [{"nope": 1}, {"scrape_interval_hours": 0}, {"scrape_interval_hours": "6"},
                                      {"ingest_enabled": "yes"}, {"max_jobs": 5}, {"max_jobs": True}])
async def test_invalid_settings_are_rejected_and_change_nothing(client, admin, session_factory, settings):
    _, h = admin
    r = await client.put("/api/v1/admin/settings", headers=h, json={"settings": settings})
    assert r.status_code == 422 and set(r.json()) == {"code", "message"}
    assert (await client.get("/api/v1/admin/settings", headers=h)).json()["settings"]["max_jobs"] == 1000
    assert await audit_rows(session_factory) == []


async def test_audit_list_is_newest_first(client, admin):
    _, h = admin
    await client.put("/api/v1/admin/settings", headers=h, json={"settings": {"max_jobs": 200}})
    await client.put("/api/v1/admin/settings", headers=h, json={"settings": {"max_jobs": 300}})
    rows = (await client.get("/api/v1/admin/audit", headers=h)).json()
    assert [r["after"]["max_jobs"] for r in rows] == [300, 200]
    assert len((await client.get("/api/v1/admin/audit", headers=h, params={"q": "SETTINGS"})).json()) == 2
    assert (await client.get("/api/v1/admin/audit", headers=h, params={"q": "%"})).json() == []
    assert (await client.get("/api/v1/admin/audit", headers=h, params={"action_prefix": "community."})).json() == []


async def test_overview_reports_community_totals(client, admin, student):
    _, admin_headers = admin
    _, student_headers = student
    topic = await client.post("/api/v1/community/topics", headers=student_headers,
                              json={"title": "Topic", "body": "Question", "category": "Data/AI"})
    assert topic.status_code == 201
    topic_id = topic.json()["id"]
    reply = await client.post(f"/api/v1/community/topics/{topic_id}/replies",
                              headers=student_headers, json={"body": "Answer"})
    assert reply.status_code == 201
    response = await client.get("/api/v1/admin/overview", headers=admin_headers)
    assert response.json() == {"jobs": 0, "community": [{"category": "Data/AI", "topics": 1, "replies": 1}]}


# --- advisor proxy ----------------------------------------------------------------------------
async def test_advisor_proxy_adds_admin_key_server_side(client, admin):
    _, h = admin
    r = await client.get("/api/v1/admin/advisor/model", headers=h)
    assert r.status_code == 200 and r.json()["tiers"][0]["tier"] == "small"
    assert "test-admin-key" not in r.text and "test-service-secret" not in r.text


async def test_set_model_is_forwarded_and_audited(client, admin, advisor, session_factory):
    _, h = admin
    r = await client.put("/api/v1/admin/advisor/model", headers=h, json={"tier": "small", "order": ["a", "b"]})
    assert r.status_code == 200
    assert list(advisor.fake.model_updates[-1].order) == ["a", "b"]
    assert [x.action for x in await audit_rows(session_factory)] == ["advisor.set_model"]


async def test_set_model_validation_and_advisor_rejection(client, admin, advisor):
    _, h = admin
    assert (await client.put("/api/v1/admin/advisor/model", headers=h, json={})).status_code == 422
    assert (await client.put("/api/v1/admin/advisor/model", headers=h, json={"tier": "small"})).status_code == 422
    advisor.fake.reject_set_model = True
    r = await client.put("/api/v1/admin/advisor/model", headers=h, json={"tier": "small", "order": ["nope"]})
    assert r.status_code == 422 and r.json()["code"] == "advisor_rejected"


async def test_probe_and_reindex_are_audited(client, admin, session_factory):
    _, h = admin
    assert (await client.post("/api/v1/admin/advisor/probe", headers=h, json={})).json()["entries"][0]["name"] == "fake"
    assert (await client.post("/api/v1/admin/advisor/reindex", headers=h)).status_code == 200
    assert [x.action for x in await audit_rows(session_factory)] == ["advisor.probe", "advisor.reindex"]


async def test_admin_advisor_routes_503_when_advisor_down(client, app, admin):
    from services.grpc.advisor_client import AdvisorClient

    _, h = admin
    app.state.advisor = AdvisorClient("127.0.0.1:1", "s", "a")
    r = await client.get("/api/v1/admin/advisor/status", headers=h)
    assert r.status_code == 503 and r.json()["code"] == "advisor_unavailable"


# --- ingest -----------------------------------------------------------------------------------
async def test_ingest_trigger_queues_a_run_and_is_audited(client, admin, monkeypatch, session_factory):
    import workers.tasks.ingest as tasks

    queued = []
    monkeypatch.setattr(tasks.run, "delay", lambda by: queued.append(by))
    _, h = admin
    r = await client.post("/api/v1/admin/ingest/run", headers=h)
    assert r.status_code == 202 and queued == ["admin"]
    assert [x.action for x in await audit_rows(session_factory)] == ["ingest.trigger"]


async def test_ingest_trigger_refused_while_running(client, admin, redis, monkeypatch):
    import workers.tasks.ingest as tasks
    from services import ingest_service

    monkeypatch.setattr(tasks.run, "delay", lambda by: pytest.fail("must not queue"))
    await redis.set(ingest_service.LOCK_NAME, "1")
    _, h = admin
    r = await client.post("/api/v1/admin/ingest/run", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "ingest_running"


async def test_ingest_trigger_503_when_queue_is_down(client, admin, monkeypatch):
    import workers.tasks.ingest as tasks

    def boom(by):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.run, "delay", boom)
    _, h = admin
    assert (await client.post("/api/v1/admin/ingest/run", headers=h)).status_code == 503


async def test_ingest_runs_list(client, admin, scraper, session_factory, settings_service):
    from services import ingest_service as svc
    from tests.fakes.scraper import make_job

    scraper.fake.catalog = [make_job(1)]
    await svc.run_ingest(session_factory, scraper, settings_service, triggered_by="admin")
    _, h = admin
    runs = (await client.get("/api/v1/admin/ingest/runs", headers=h)).json()
    assert runs[0]["status"] == "success" and runs[0]["new_jobs"] == 1 and runs[0]["triggered_by"] == "admin"
