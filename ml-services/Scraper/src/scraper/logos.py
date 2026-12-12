"""Bounded process-local cache for optional company-logo enrichment."""
import asyncio
import logging
import unicodedata
from collections import OrderedDict
from time import monotonic

from .logo_http import logo_session
from .logo_pipeline import RESOLVER_VERSION, get_company_logo

log = logging.getLogger(__name__)

CONCURRENCY = 8
CACHE_MAX = 512
POSITIVE_TTL = 24 * 3600
NEGATIVE_TTL = 120
_cache = OrderedDict()


def _cache_key(name):
    normalized = unicodedata.normalize("NFKC", name).casefold()
    return RESOLVER_VERSION, " ".join(normalized.split())


async def find_logos(names) -> dict[str, str]:
    """Look up distinct normalized names and bound both cache size and request concurrency."""
    by_key = {}
    for name in names:
        if isinstance(name, str) and name.strip() and len(name) <= 300:
            by_key.setdefault(_cache_key(name), []).append(name)
    found, missing = {}, []
    now = monotonic()
    for cache_key, originals in by_key.items():
        cached = _cache.get(cache_key)
        if cached and cached[0] > now:
            _cache.move_to_end(cache_key)
            if cached[1]:
                found.update(dict.fromkeys(originals, cached[1]))
        else:
            _cache.pop(cache_key, None)
            missing.append(cache_key)

    if missing:
        search_slots = asyncio.Semaphore(CONCURRENCY)
        async with logo_session(CONCURRENCY) as session:
            for offset in range(0, len(missing), CONCURRENCY):
                batch = missing[offset:offset + CONCURRENCY]
                results = await asyncio.gather(
                    *(get_company_logo(session, by_key[cache_key][0], search_slots) for cache_key in batch),
                    return_exceptions=True,
                )
                for cache_key, result in zip(batch, results):
                    if isinstance(result, BaseException):
                        log.warning("Company logo lookup failed: %s", type(result).__name__)
                        continue
                    logo = result.get("logo")
                    if logo:
                        found.update(dict.fromkeys(by_key[cache_key], logo))
                    _cache[cache_key] = monotonic() + (POSITIVE_TTL if logo else NEGATIVE_TTL), logo
                    _cache.move_to_end(cache_key)
                    while len(_cache) > CACHE_MAX:
                        _cache.popitem(last=False)
    log.info("Logos: found %d of %d companies", len({_cache_key(name) for name in found}), len(by_key))
    return found
