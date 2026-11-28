import grpc
import pytest
from grpc_health.v1 import health_pb2

from services.grpc.advisor_client import AdvisorClient, AdvisorUnavailable
from tests.fakes import advisor as fake_advisor


async def test_scraper_health_serving(scraper):
    await scraper.check_health(timeout=2)


async def test_scraper_health_not_serving(scraper, scraper_server):
    _, health_servicer, _ = scraper_server
    health_servicer.set("", health_pb2.HealthCheckResponse.NOT_SERVING)
    with pytest.raises(RuntimeError, match="NOT_SERVING"):
        await scraper.check_health(timeout=2)


async def test_scraper_health_unreachable():
    from services.grpc.scraper_client import ScraperClient

    client = ScraperClient("127.0.0.1:1")
    with pytest.raises(grpc.aio.AioRpcError):
        await client.check_health(timeout=1)
    await client.close()


async def test_advisor_status_sends_service_secret(advisor):
    status = await advisor.get_status()
    assert status["index_state"] == "ready"


async def test_advisor_wrong_secret_is_unavailable_not_retryable(advisor_server):
    _, target = advisor_server
    client = AdvisorClient(target, "wrong-secret", fake_advisor.ADMIN_KEY)
    with pytest.raises(AdvisorUnavailable) as exc:
        await client.get_status()
    assert exc.value.retryable is False
    await client.close()


async def test_advisor_admin_calls_need_admin_key(advisor_server):
    _, target = advisor_server
    client = AdvisorClient(target, fake_advisor.SECRET, "wrong-admin-key")
    with pytest.raises(AdvisorUnavailable):
        await client.get_model_config()
    assert (await client.get_status())["index_state"] == "ready"  # non-admin call still fine
    await client.close()


async def test_advisor_unreachable_is_retryable():
    client = AdvisorClient("127.0.0.1:1", "s", "a")
    with pytest.raises(AdvisorUnavailable) as exc:
        await client.get_status(timeout=1)
    assert exc.value.retryable is True
    await client.close()


async def test_profile_upsert_never_allows_memory(advisor):
    await advisor.upsert_profile(user_id="u1", program_id="P", current_semester="3.1", target_cluster="Data & AI",
                                 skills=["Python"], goals=[], constraints=[])
    sent = advisor.fake.profiles[0]
    assert sent.user_id == "u1" and dict(sent.consent) == {"store_memory": False}
