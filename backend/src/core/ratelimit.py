import logging

from redis.asyncio import Redis

from core.exceptions import AppError

log = logging.getLogger(__name__)


async def hit(redis: Redis, key: str, limit: int, window_seconds: int) -> None:
    """Fixed-window counter. Raises 429 when `limit` is exceeded. Fails open if Redis is down
    (the site must not lock everyone out because the cache is unavailable)."""
    full = f"rl:{key}"
    try:
        count = await redis.incr(full)
        if count == 1:
            await redis.expire(full, window_seconds)
        if count > limit:
            ttl = await redis.ttl(full)
            retry = max(int(ttl), 1)
            raise AppError("too many requests, slow down", code="rate_limited", status_code=429,
                           headers={"Retry-After": str(retry)})
    except AppError:
        raise
    except Exception:  # noqa: BLE001
        log.warning("rate limiter unavailable; allowing request")
