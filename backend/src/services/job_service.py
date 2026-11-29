from datetime import datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core import clusters
from models.job import Job, JobSkill
from schemas.job import JobOut


def _when():
    return func.coalesce(Job.posted_at, Job.collected_at)


def _to_out(job: Job, skills: list[str], *, with_description: bool) -> JobOut:
    return JobOut(
        key=job.key, title=job.title, company=job.company, cluster=clusters.to_name(job.cluster),
        company_logo_url=job.company_logo_url or None,
        skills=sorted(skills), location=job.location or None, posted_at=job.posted_at,
        collected_at=job.collected_at, link=job.link,
        description=job.description if with_description else None,
    )


async def search(
    session: AsyncSession,
    *,
    now: datetime,
    query: str | None,
    cluster_slug: str | None,
    skills: list[str],
    location: str | None,
    posted_within_days: int | None,
    limit: int,
    offset: int,
) -> tuple[list[JobOut], int]:
    # Non-IT postings ("other") are stored but never shown unless asked for by name.
    conds = [Job.cluster == cluster_slug] if cluster_slug else [Job.cluster != clusters.OTHER]
    if query:
        conds.append(Job.title.icontains(query, autoescape=True) | Job.company.icontains(query, autoescape=True)
                     | Job.description.icontains(query, autoescape=True))
    if location:
        conds.append(Job.location.icontains(location, autoescape=True))
    if posted_within_days:
        conds.append(_when() >= now - timedelta(days=posted_within_days))
    for skill in skills:  # a job must have ALL requested skills
        conds.append(Job.key.in_(select(JobSkill.job_key).where(JobSkill.skill == skill)))

    where = and_(*conds)
    total = (await session.execute(select(func.count()).select_from(Job).where(where))).scalar_one()
    page = (await session.execute(
        select(Job).where(where).order_by(_when().desc(), Job.key).limit(limit).offset(offset)
    )).scalars().all()
    by_key = await _skills_for(session, [j.key for j in page])
    return [_to_out(j, by_key.get(j.key, []), with_description=False) for j in page], total


async def get(session: AsyncSession, key: str) -> JobOut | None:
    job = await session.get(Job, key)
    if job is None:
        return None
    by_key = await _skills_for(session, [key])
    return _to_out(job, by_key.get(key, []), with_description=True)


async def _skills_for(session: AsyncSession, keys: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not keys:
        return out
    rows = await session.execute(select(JobSkill.job_key, JobSkill.skill).where(JobSkill.job_key.in_(keys)))
    for key, skill in rows:
        out.setdefault(key, []).append(skill)
    return out
