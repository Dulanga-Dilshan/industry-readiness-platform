import asyncio
import logging

from services.grpc.advisor_client import AdvisorUnavailable
from workers.celery_app import celery_app
from workers.runtime import worker_context

log = logging.getLogger(__name__)


async def _delete(user_id: str) -> None:
    async with worker_context() as ctx:
        await ctx.advisor.delete_user(user_id)


@celery_app.task(
    name="advisor.delete_user",
    bind=True,
    max_retries=8,
    retry_backoff=True,  # 1s, 2s, 4s ... capped by retry_backoff_max
    retry_backoff_max=900,
)
def delete_user(self, user_id: str) -> str:
    """Account deletion: the database row is already gone; make sure the advisor forgets too."""
    try:
        asyncio.run(_delete(user_id))
    except AdvisorUnavailable as exc:
        log.warning("advisor delete retry: %s", exc)
        raise self.retry(exc=exc)
    return "deleted"
