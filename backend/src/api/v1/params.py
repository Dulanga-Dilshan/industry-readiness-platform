"""Shared query-parameter helpers for the analytics and job routes."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from core import clusters
from core.exceptions import AppError
from core.skills import canonical_skill
from services.ingest_service import latest_as_of


def cluster_or_422(value: str | None) -> str | None:
    """Accepts the API name, a slug, or the scraper label; returns the slug."""
    if not value:
        return None
    slug = clusters.to_slug(value)
    if slug is None:
        raise AppError(
            f"unknown cluster '{value}'; use one of: {', '.join(clusters.NAMES)}",
            code="validation_error", status_code=422,
        )
    return slug


def skill_or_422(value: str | None) -> str | None:
    if not value:
        return None
    skill = canonical_skill(value)
    if skill is None:
        raise AppError(f"unknown skill '{value}'", code="validation_error", status_code=422)
    return skill


async def require_as_of(session: AsyncSession) -> datetime:
    as_of = await latest_as_of(session)
    if as_of is None:
        raise AppError(
            "no data yet: the first scrape has not completed", code="no_data", status_code=503
        )
    return as_of
