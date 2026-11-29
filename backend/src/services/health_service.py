"""Readiness checks with a short Redis cache.

Postgres and Redis are required. Scraper and advisor are optional at runtime (plan
section 2): if they are down the backend reports `degraded` but keeps serving.
"""

import json
import logging
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis

from schemas.health import CheckResult, ReadyResponse

log = logging.getLogger(__name__)

CACHE_KEY = "health:ready"
REQUIRED = ("postgres", "redis")

Check = Callable[[], Awaitable[None]]


class HealthService:
    def __init__(self, checks: dict[str, Check], redis: Redis, cache_seconds: int) -> None:
        self._checks = checks
        self._redis = redis
        self._cache_seconds = cache_seconds

    async def readiness(self) -> ReadyResponse:
        cached = await self._read_cache()
        if cached is not None:
            return cached

        checks: dict[str, CheckResult] = {}
        for name, check in self._checks.items():
            try:
                await check()
                checks[name] = CheckResult(ok=True)
            except Exception as exc:  # noqa: BLE001 - report any failure, never raise
                log.warning("health check %s failed: %s", name, type(exc).__name__)
                checks[name] = CheckResult(ok=False, detail=type(exc).__name__)

        if any(not checks[n].ok for n in REQUIRED if n in checks):
            status = "down"
        elif any(not c.ok for c in checks.values()):
            status = "degraded"
        else:
            status = "ok"
        result = ReadyResponse(status=status, checks=checks)
        await self._write_cache(result)
        return result

    async def _read_cache(self) -> ReadyResponse | None:
        try:
            raw = await self._redis.get(CACHE_KEY)
            return ReadyResponse.model_validate(json.loads(raw)) if raw else None
        except Exception:  # noqa: BLE001 - cache problems must not break health
            return None

    async def _write_cache(self, result: ReadyResponse) -> None:
        try:
            await self._redis.set(CACHE_KEY, result.model_dump_json(), ex=self._cache_seconds)
        except Exception:  # noqa: BLE001
            pass
