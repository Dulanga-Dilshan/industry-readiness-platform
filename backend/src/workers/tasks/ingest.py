import asyncio
import logging

from redis.exceptions import LockError

from core.timeutil import utcnow
from services import ingest_service as svc
from workers.celery_app import celery_app
from workers.runtime import WorkerContext, worker_context

log = logging.getLogger(__name__)


async def _is_due(ctx: WorkerContext) -> bool:
    cfg = await ctx.settings.get_all()
    async with ctx.session_factory() as session:
        last = await svc.last_run(session)
    return svc.is_due(
        enabled=bool(cfg["ingest_enabled"]),
        interval_hours=int(cfg["scrape_interval_hours"]),
        last=last,
        now=utcnow(),
    )


async def _tick() -> str:
    async with worker_context() as ctx:
        if not await _is_due(ctx):
            return "not due"
        run.delay("schedule")
        return "queued"


async def _run(triggered_by: str) -> str:
    async with worker_context() as ctx:
        lock = ctx.redis.lock(svc.LOCK_NAME, timeout=svc.LOCK_SECONDS)
        if not await lock.acquire(blocking=False):
            return "busy"  # another run is in progress: never two at once
        try:
            # tick may have queued this twice before the first run row existed: re-check.
            if triggered_by == "schedule" and not await _is_due(ctx):
                return "not due"
            result = await svc.run_ingest(ctx.session_factory, ctx.scraper, ctx.settings, triggered_by=triggered_by)
            return f"{result.status}: {result.new_jobs} new, {result.pruned} pruned"
        finally:
            try:
                await lock.release()
            except LockError:
                log.warning("ingest lock expired before release")


@celery_app.task(name="ingest.tick")
def tick() -> str:
    """Every minute: is a run due? The interval is an admin setting, so beat's schedule is static."""
    return asyncio.run(_tick())


@celery_app.task(name="ingest.run")
def run(triggered_by: str = "schedule") -> str:
    return asyncio.run(_run(triggered_by))
