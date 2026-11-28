from typing import Annotated

from fastapi import APIRouter, Query

from api.deps import DbDep, Reader
from api.v1.params import cluster_or_422, skill_or_422
from core.exceptions import NotFoundError
from core.timeutil import utcnow
from schemas.job import JobDetail, JobList
from services import ingest_service, job_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobList, response_model_exclude_none=True)
async def list_jobs(
    _: Reader,
    db: DbDep,
    query: Annotated[str | None, Query(max_length=120)] = None,
    cluster: str | None = None,
    skills: Annotated[str | None, Query(description="comma separated; a job must have all of them")] = None,
    location: Annotated[str | None, Query(max_length=60)] = None,
    posted_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobList:
    wanted = [skill_or_422(s) for s in (skills or "").split(",") if s.strip()]
    items, total = await job_service.search(
        db, now=utcnow(), query=query, cluster_slug=cluster_or_422(cluster), skills=wanted,
        location=location, posted_within_days=posted_within_days, limit=limit, offset=offset,
    )
    return JobList(as_of=await ingest_service.latest_as_of(db), total=total, items=items)


@router.get("/{key:path}", response_model=JobDetail, response_model_exclude_none=True)
async def get_job(key: str, _: Reader, db: DbDep) -> JobDetail:
    job = await job_service.get(db, key)
    if job is None:
        raise NotFoundError("unknown job", code="job_not_found")
    return JobDetail(job=job)
