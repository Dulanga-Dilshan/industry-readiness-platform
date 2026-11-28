from typing import Annotated, Literal

from fastapi import APIRouter, Query

from api.deps import DbDep, Reader
from api.v1.params import cluster_or_422, require_as_of, skill_or_422
from core.timeutil import utcnow
from schemas.analytics import ClusterDemand, DemandTrend, TopSkills
from services import analytics_service as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])

Window = Annotated[Literal["24h", "30d", "6m", "1y"], Query()]


@router.get("/cluster-demand", response_model=ClusterDemand)
async def cluster_demand(_: Reader, db: DbDep, window: Window = "6m") -> ClusterDemand:
    """Postings per cluster in the window, with `share_pct` computed here."""
    as_of = await require_as_of(db)
    return ClusterDemand(as_of=as_of, items=await svc.cluster_demand(db, window, utcnow()))


@router.get("/top-skills", response_model=TopSkills)
async def top_skills(
    _: Reader,
    db: DbDep,
    cluster: str | None = None,
    window: Window = "6m",
    limit: Annotated[int, Query(ge=1, le=30)] = 15,
) -> TopSkills:
    """Most demanded skills (all clusters combined when `cluster` is omitted)."""
    slug = cluster_or_422(cluster)
    as_of = await require_as_of(db)
    return TopSkills(as_of=as_of, items=await svc.top_skills(db, window, utcnow(), slug, limit))


@router.get("/demand-trend", response_model=DemandTrend)
async def demand_trend(
    _: Reader,
    db: DbDep,
    cluster: str | None = None,
    skill: str | None = None,
    window: Window = "6m",
    granularity: Literal["month"] = "month",
) -> DemandTrend:
    """Monthly counts for a cluster, a skill, or a skill within a cluster (give at least one)."""
    slug = cluster_or_422(cluster)
    canonical = skill_or_422(skill)
    if not slug and not canonical:
        from core.exceptions import AppError

        raise AppError("give a cluster or a skill", code="validation_error", status_code=422)
    as_of = await require_as_of(db)
    return DemandTrend(as_of=as_of, series=await svc.demand_trend(db, window, utcnow(), slug, canonical))
