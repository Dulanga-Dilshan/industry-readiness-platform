import os

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from backend.main import create_app
from core.config import Settings, get_settings
from db.session import create_session_factory
from models import Base
from services import auth_service
from services.grpc.advisor_client import AdvisorClient
from services.grpc.scraper_client import ScraperClient
from services.health_service import HealthService
from services.settings_service import SettingsService
from tests.fakes import advisor as fake_advisor
from tests.fakes import scraper as fake_scraper

# Tests run on in-memory SQLite by default; set TEST_DATABASE_URL to run them on PostgreSQL.
TEST_DB = os.environ.get("TEST_DATABASE_URL", "sqlite+aiosqlite://")


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch):
    """Tests use the built-in defaults, never the developer's .env or shell variables."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def engine():
    kwargs = {"poolclass": StaticPool} if TEST_DB.startswith("sqlite") else {}
    eng = create_async_engine(TEST_DB, **kwargs)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest.fixture
def session_factory(engine):
    return create_session_factory(engine)


@pytest.fixture
def redis():
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


@pytest.fixture
def settings_service(session_factory, redis):
    return SettingsService(session_factory, redis)


@pytest.fixture
async def scraper_server():
    server, servicer, health_servicer, target = await fake_scraper.start_fake_scraper()
    yield servicer, health_servicer, target
    await server.stop(None)


@pytest.fixture
async def advisor_server():
    server, servicer, target = await fake_advisor.start_fake_advisor()
    yield servicer, target
    await server.stop(None)


@pytest.fixture
async def scraper(scraper_server):
    servicer, _, target = scraper_server
    client = ScraperClient(target, retries=3, backoff_seconds=0)
    client.fake = servicer
    yield client
    await client.close()


@pytest.fixture
async def advisor(advisor_server):
    servicer, target = advisor_server
    client = AdvisorClient(target, fake_advisor.SECRET, fake_advisor.ADMIN_KEY)
    client.fake = servicer
    yield client
    await client.close()


@pytest.fixture
async def app(engine, session_factory, redis, settings_service, scraper, advisor):
    app = create_app()  # lifespan is not run by ASGITransport; wire the fakes by hand
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.redis = redis
    app.state.settings_service = settings_service
    app.state.scraper = scraper
    app.state.advisor = advisor

    async def ok() -> None:
        return None

    app.state.health_service = HealthService(
        {"postgres": ok, "redis": ok, "scraper": ok, "advisor": ok}, redis, cache_seconds=10
    )
    return app


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def make_user(session_factory, client):
    """Create a user and return (user_id, auth headers)."""

    async def make(email="student@example.com", password="correct-horse", role="student"):
        async with session_factory() as session:
            user = await auth_service.register(session, email, password, role=role)
            user_id = user.id
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return user_id, {"Authorization": f"Bearer {r.json()['access_token']}"}

    return make


@pytest.fixture
async def student(make_user):
    return await make_user()


@pytest.fixture
async def admin(make_user):
    return await make_user("admin@example.com", "admin-password", role="admin")


SERVICE_HEADERS = {"X-Service-Secret": "dev-service-secret", "X-User-Id": "some-student"}
