from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.config import get_settings


def create_engine(*, null_pool: bool = False) -> AsyncEngine:
    """null_pool=True for Celery tasks (a fresh engine per asyncio.run)."""
    kwargs = {"poolclass": NullPool} if null_pool else {"pool_pre_ping": True}
    return create_async_engine(get_settings().database_url, **kwargs)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
