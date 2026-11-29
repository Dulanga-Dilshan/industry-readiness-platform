"""Admin-editable system settings (plan 5.6): database is the source of truth, Redis caches."""

import json
import logging
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.exceptions import AppError
from models.settings import AppSetting

log = logging.getLogger(__name__)
CACHE_KEY = "settings:all"
CACHE_TTL = 300


@dataclass(frozen=True)
class Spec:
    type: type
    default: object
    min: int | None = None
    max: int | None = None
    description: str = ""


SPECS: dict[str, Spec] = {
    "scrape_interval_hours": Spec(int, 24, 1, 168, "Hours between scheduled scrapes"),
    "ingest_enabled": Spec(bool, True, description="Turn the scheduled scrape on or off"),
    "scrape_max_age_days": Spec(int, 0, 0, 365, "Ignore postings older than this (0 = scraper default)"),
    "max_jobs": Spec(int, 1000, 100, 100_000, "Keep at most this many jobs; the oldest are deleted"),
    "seen_keys_retention_days": Spec(int, 180, 30, 3650, "How long collected job keys are remembered"),
}


def validate(key: str, value: object) -> object:
    spec = SPECS.get(key)
    if spec is None:
        raise AppError(f"unknown setting: {key}", code="unknown_setting", status_code=422)
    if spec.type is bool:
        if not isinstance(value, bool):
            raise AppError(f"{key} must be true or false", code="invalid_setting", status_code=422)
        return value
    if not isinstance(value, int) or isinstance(value, bool):
        raise AppError(f"{key} must be an integer", code="invalid_setting", status_code=422)
    if (spec.min is not None and value < spec.min) or (spec.max is not None and value > spec.max):
        raise AppError(f"{key} must be between {spec.min} and {spec.max}", code="invalid_setting", status_code=422)
    return value


class SettingsService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], redis: Redis | None) -> None:
        self._sf = session_factory
        self._redis = redis

    async def get_all(self) -> dict[str, object]:
        cached = await self._cache_get()
        if cached is not None:
            return cached
        async with self._sf() as session:
            rows = (await session.execute(select(AppSetting))).scalars().all()
        values = {k: s.default for k, s in SPECS.items()}
        for row in rows:
            if row.key in SPECS:
                values[row.key] = row.value
        await self._cache_set(values)
        return values

    async def get(self, key: str) -> object:
        return (await self.get_all())[key]

    async def set_many(
        self, session: AsyncSession, updates: dict[str, object], user_id: str | None
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Validates and writes in the caller's session (so the audit row commits with it).
        Returns (before, after) for the changed keys. Call `invalidate()` after commit."""
        clean = {k: validate(k, v) for k, v in updates.items()}
        before_all = await self._read_db(session)
        before, after = {}, {}
        for key, value in clean.items():
            if before_all[key] == value:
                continue
            before[key], after[key] = before_all[key], value
            row = await session.get(AppSetting, key)
            if row is None:
                session.add(AppSetting(key=key, value=value, updated_by=user_id))
            else:
                row.value, row.updated_by = value, user_id
        return before, after

    async def invalidate(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.delete(CACHE_KEY)
            except Exception:  # noqa: BLE001
                log.warning("could not clear settings cache")

    async def _read_db(self, session: AsyncSession) -> dict[str, object]:
        values = {k: s.default for k, s in SPECS.items()}
        for row in (await session.execute(select(AppSetting))).scalars():
            if row.key in SPECS:
                values[row.key] = row.value
        return values

    async def _cache_get(self) -> dict[str, object] | None:
        if self._redis is None:
            return None
        try:
            raw = await self._redis.get(CACHE_KEY)
            return json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001 - cache problems fall back to the database
            return None

    async def _cache_set(self, values: dict[str, object]) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.set(CACHE_KEY, json.dumps(values), ex=CACHE_TTL)
        except Exception:  # noqa: BLE001
            pass
