"""Analytics read side (plan 5.2). Everything reads the daily_* tables, so pruning old jobs never
changes history. Shares are computed here; consumers (and the advisor) never do arithmetic."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core import clusters
from models.analytics import DailyClusterCount, DailySkillCount
from schemas.analytics import ClusterDemandItem, SkillItem, TrendPoint

WINDOWS: dict[str, timedelta] = {
    "24h": timedelta(days=1),
    "30d": timedelta(days=30),
    "6m": timedelta(days=183),
    "1y": timedelta(days=365),
}


def window_start(window: str, now: datetime) -> date:
    return (now - WINDOWS[window]).date()


async def cluster_demand(session: AsyncSession, window: str, now: datetime) -> list[ClusterDemandItem]:
    start = window_start(window, now)
    rows = (await session.execute(
        select(DailyClusterCount.cluster, func.sum(DailyClusterCount.count))
        .where(DailyClusterCount.day >= start)
        .group_by(DailyClusterCount.cluster)
    )).all()
    counts = {cluster: int(total) for cluster, total in rows}
    total = sum(counts.get(s, 0) for s in clusters.SLUGS)
    return [
        ClusterDemandItem(
            cluster=clusters.to_name(s),
            count=counts.get(s, 0),
            share_pct=round(100 * counts.get(s, 0) / total, 1) if total else 0.0,
        )
        for s in clusters.SLUGS
    ]


async def top_skills(
    session: AsyncSession, window: str, now: datetime, cluster_slug: str | None, limit: int
) -> list[SkillItem]:
    total = func.sum(DailySkillCount.count)
    q = select(DailySkillCount.skill, total).where(DailySkillCount.day >= window_start(window, now))
    if cluster_slug:
        q = q.where(DailySkillCount.cluster == cluster_slug)
    q = q.group_by(DailySkillCount.skill).order_by(total.desc(), DailySkillCount.skill).limit(limit)
    return [SkillItem(skill=s, count=int(n)) for s, n in (await session.execute(q)).all()]


async def demand_trend(
    session: AsyncSession, window: str, now: datetime, cluster_slug: str | None, skill: str | None
) -> list[TrendPoint]:
    """Monthly counts for a cluster, a skill, or a skill inside a cluster. Months without data
    appear with 0 so charts have no gaps. The first and last months can be partial."""
    start = window_start(window, now)
    if skill:
        q = select(DailySkillCount.day, DailySkillCount.count).where(
            DailySkillCount.day >= start, DailySkillCount.skill == skill
        )
        if cluster_slug:
            q = q.where(DailySkillCount.cluster == cluster_slug)
    else:
        q = select(DailyClusterCount.day, DailyClusterCount.count).where(
            DailyClusterCount.day >= start, DailyClusterCount.cluster == cluster_slug
        )
    by_month: dict[str, int] = defaultdict(int)
    for day, count in (await session.execute(q)).all():
        by_month[f"{day.year:04d}-{day.month:02d}"] += int(count)

    series, y, m = [], start.year, start.month
    while (y, m) <= (now.year, now.month):
        period = f"{y:04d}-{m:02d}"
        series.append(TrendPoint(period=period, count=by_month.get(period, 0)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return series
