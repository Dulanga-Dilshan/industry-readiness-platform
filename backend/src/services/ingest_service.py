"""Scheduled ingest (plan 5.1): scrape -> store new jobs -> daily counts -> prune.

Everything that changes data happens in ONE transaction, so a crash never leaves jobs without
their counts. The scraper is only called once the run row exists, and a failed or partial run
never advances `as_of`.
"""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core import clusters
from core.timeutil import utcnow
from models.analytics import DailyClusterCount, DailySkillCount
from models.ingest import FAILED, PARTIAL, RUNNING, SUCCESS, IngestRun
from models.job import Job, JobSkill, SeenJobKey
from services.db_utils import upsert_increment
from services.grpc.scraper_client import ScrapedJob, ScraperClient, ScraperUnavailable
from services.settings_service import SettingsService

log = logging.getLogger(__name__)

LOCK_NAME = "lock:ingest"
LOCK_SECONDS = 30 * 60
ABANDONED_AFTER = timedelta(hours=1)  # a "running" row older than this is a crashed run
FAILED_RETRY = timedelta(hours=1)  # after a failed run, try again sooner than the full interval
CHUNK = 500


@dataclass
class IngestResult:
    run_id: int
    status: str
    total: int = 0
    new_jobs: int = 0
    pruned: int = 0
    error: str | None = None


def is_due(*, enabled: bool, interval_hours: int, last: IngestRun | None, now: datetime) -> bool:
    """Is a scheduled run due? `last` is the most recent run of any status."""
    if not enabled:
        return False
    if last is None:
        return True
    interval = timedelta(hours=interval_hours)
    if last.status == RUNNING:
        return now - last.started_at >= ABANDONED_AFTER
    wait = min(interval, FAILED_RETRY) if last.status == FAILED else interval
    return now - last.started_at >= wait


async def last_run(session: AsyncSession) -> IngestRun | None:
    q = select(IngestRun).order_by(IngestRun.started_at.desc(), IngestRun.id.desc()).limit(1)
    return (await session.execute(q)).scalar_one_or_none()


async def latest_as_of(session: AsyncSession) -> datetime | None:
    """Finish time of the latest successful (or partial) run: what analytics report as `as_of`."""
    q = select(func.max(IngestRun.finished_at)).where(IngestRun.status.in_([SUCCESS, PARTIAL]))
    return (await session.execute(q)).scalar_one()


async def is_running(redis: Redis) -> bool:
    return bool(await redis.exists(LOCK_NAME))


async def run_ingest(
    session_factory: async_sessionmaker[AsyncSession],
    scraper: ScraperClient,
    settings: SettingsService,
    *,
    triggered_by: str,
    now: datetime | None = None,
) -> IngestResult:
    now = now or utcnow()
    cfg = await settings.get_all()

    async with session_factory() as session:
        # A crashed worker leaves a "running" row behind; close it so it cannot block the schedule.
        stale = (await session.execute(
            select(IngestRun).where(IngestRun.status == RUNNING, IngestRun.started_at < now - ABANDONED_AFTER)
        )).scalars().all()
        for old in stale:
            old.status, old.finished_at = FAILED, now
            old.errors = {"run": "abandoned (worker stopped before finishing)"}
        run = IngestRun(started_at=now, status=RUNNING, triggered_by=triggered_by)
        session.add(run)
        await session.commit()
        run_id = run.id
        known = set((await session.execute(select(SeenJobKey.key))).scalars())

    try:
        jobs, summary = await scraper.scrape_latest(
            sorted(known), max_age_days=int(cfg["scrape_max_age_days"])
        )
    except ScraperUnavailable as exc:
        log.error("ingest %s failed: %s", run_id, exc)
        async with session_factory() as session:
            run = await session.get(IngestRun, run_id)
            run.status, run.finished_at, run.errors = FAILED, utcnow(), {"scraper": str(exc)}
            await session.commit()
        return IngestResult(run_id, FAILED, error=str(exc))

    async with session_factory() as session:
        run = await session.get(IngestRun, run_id)
        new_jobs = _pick_new(jobs, known, now)
        await _store(session, new_jobs, now)
        pruned = await _prune(session, int(cfg["max_jobs"]), int(cfg["seen_keys_retention_days"]), now)

        if summary.errors and not any(summary.counts.values()):
            status = FAILED
        elif summary.errors:
            status = PARTIAL
        else:
            status = SUCCESS
        run.status, run.finished_at = status, utcnow()
        run.total, run.new_jobs = summary.total, len(new_jobs)
        run.per_source_counts, run.errors = dict(summary.counts), dict(summary.errors)
        await session.commit()

    log.info("ingest %s %s: %d new, %d pruned", run_id, status, len(new_jobs), pruned)
    return IngestResult(run_id, status, summary.total, len(new_jobs), pruned)


def _pick_new(jobs: list[ScrapedJob], known: set[str], now: datetime) -> list[tuple[ScrapedJob, datetime]]:
    """New jobs only (known ones come back empty and are ignored), once per key.
    Returns (job, collected_at) pairs; collected_at = the scraper's scraped_at, else now."""
    seen: set[str] = set()
    out = []
    for job in jobs:
        if not job.is_new or job.key in known or job.key in seen:
            continue
        seen.add(job.key)
        out.append((job, job.scraped_at or now))
    return out


def _count_day(job: ScrapedJob, collected_at: datetime):
    """Jobs are counted on COALESCE(posted_at, collected_at); a future date is clamped."""
    when = job.posted_at or collected_at
    return min(when, collected_at).date()


async def _store(session: AsyncSession, new_jobs: list[tuple[ScrapedJob, datetime]], now: datetime) -> None:
    cluster_counts: Counter = Counter()
    skill_counts: Counter = Counter()
    for job, collected_at in new_jobs:
        slug = job.cluster if job.cluster in clusters.SLUGS else clusters.OTHER
        skills = sorted({s for s in job.skills if s})
        session.add(Job(
            key=job.key, source=job.source, source_id=job.source_id, title=job.title[:500],
            company=job.company[:300], company_logo_url=job.company_logo_url, location=job.location[:300], link=job.link[:1000],
            description=job.description, posted_at=job.posted_at, collected_at=collected_at,
            cluster=slug, confidence=job.confidence,
        ))
        session.add(SeenJobKey(key=job.key, first_seen_at=now))
        # Flush the job row before its skills: SQLAlchemy orders by dependency anyway, but the
        # explicit adds keep the intent obvious.
        for skill in skills:
            session.add(JobSkill(job_key=job.key, skill=skill[:80]))
        if slug != clusters.OTHER:  # non-IT postings are stored but never counted
            day = _count_day(job, collected_at)
            cluster_counts[(day, slug)] += 1
            for skill in skills:
                skill_counts[(day, slug, skill[:80])] += 1
    await session.flush()
    await upsert_increment(
        session, DailyClusterCount,
        [{"day": d, "cluster": c, "count": n} for (d, c), n in cluster_counts.items()],
        ["day", "cluster"],
    )
    await upsert_increment(
        session, DailySkillCount,
        [{"day": d, "cluster": c, "skill": s, "count": n} for (d, c, s), n in skill_counts.items()],
        ["day", "cluster", "skill"],
    )


async def _prune(session: AsyncSession, max_jobs: int, retention_days: int, now: datetime) -> int:
    """Delete the oldest jobs beyond the cap, and seen keys past retention. Daily counts stay."""
    total = (await session.execute(select(func.count()).select_from(Job))).scalar_one()
    pruned = 0
    if total > max_jobs:
        order = (Job.collected_at.asc(), func.coalesce(Job.posted_at, Job.collected_at).asc(), Job.key.asc())
        keys = (await session.execute(select(Job.key).order_by(*order).limit(total - max_jobs))).scalars().all()
        for i in range(0, len(keys), CHUNK):
            part = keys[i : i + CHUNK]
            await session.execute(delete(JobSkill).where(JobSkill.job_key.in_(part)))
            await session.execute(delete(Job).where(Job.key.in_(part)))
        pruned = len(keys)
    await session.execute(delete(SeenJobKey).where(SeenJobKey.first_seen_at < now - timedelta(days=retention_days)))
    return pruned
