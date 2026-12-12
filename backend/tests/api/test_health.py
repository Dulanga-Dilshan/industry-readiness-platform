import pytest

from services.health_service import HealthService


@pytest.fixture
def checks():
    async def ok():
        return None

    return {"postgres": ok, "redis": ok, "scraper": ok, "advisor": ok}


@pytest.fixture
def wire(app, redis, checks):
    app.state.health_service = HealthService(checks, redis, cache_seconds=10)


async def test_liveness(client):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_prometheus_metrics_are_exposed(client):
    await client.get("/api/v1/health")
    response = await client.get("/metrics")

    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert 'handler="/health"' in response.text


async def test_ready_all_ok(client, wire):
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"postgres", "redis", "scraper", "advisor"}


async def test_ready_degraded_when_ml_service_down(client, wire, checks):
    async def boom():
        raise ConnectionError("scraper unreachable")

    checks["scraper"] = boom
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200  # the rest of the site still works
    assert r.json()["status"] == "degraded"
    assert r.json()["checks"]["scraper"] == {"ok": False, "detail": "ConnectionError"}
    assert r.json()["checks"]["advisor"]["ok"] is True


async def test_ready_503_when_postgres_down(client, wire, checks):
    async def boom():
        raise OSError("db down")

    checks["postgres"] = boom
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503 and r.json()["status"] == "down"


async def test_ready_is_cached_briefly(client, wire, checks):
    calls = 0

    async def counting():
        nonlocal calls
        calls += 1

    checks["scraper"] = counting
    await client.get("/api/v1/health/ready")
    await client.get("/api/v1/health/ready")
    assert calls == 1


async def test_error_shape_for_unknown_route(client):
    r = await client.get("/api/v1/nope")
    assert r.status_code == 404 and set(r.json()) == {"code", "message"}


async def test_cors_is_not_wildcard(client):
    evil = await client.options(
        "/api/v1/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in evil.headers
    good = await client.options(
        "/api/v1/health", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"}
    )
    assert good.headers["access-control-allow-origin"] == "http://localhost:3000"
