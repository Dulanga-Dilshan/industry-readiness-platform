"""Per-task resources. Celery tasks are sync, so each task runs `asyncio.run` and builds a fresh
engine (NullPool) and clients, then closes them: nothing async is shared between tasks."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.config import get_settings
from db.redis import create_redis
from db.session import create_engine, create_session_factory
from services.grpc.advisor_client import AdvisorClient
from services.grpc.scraper_client import ScraperClient
from services.settings_service import SettingsService


@dataclass
class WorkerContext:
    session_factory: async_sessionmaker[AsyncSession]
    redis: Redis
    settings: SettingsService
    scraper: ScraperClient
    advisor: AdvisorClient


@asynccontextmanager
async def worker_context() -> AsyncIterator[WorkerContext]:
    cfg = get_settings()
    engine = create_engine(null_pool=True)
    redis = create_redis()
    scraper = ScraperClient(cfg.scraper_url, use_job_index=cfg.scraper_job_index_enabled)
    advisor = AdvisorClient(cfg.advisor_url, cfg.advisor_service_secret, cfg.advisor_admin_key)
    sf = create_session_factory(engine)
    try:
        yield WorkerContext(sf, redis, SettingsService(sf, redis), scraper, advisor)
    finally:
        await scraper.close()
        await advisor.close()
        await redis.aclose()
        await engine.dispose()
