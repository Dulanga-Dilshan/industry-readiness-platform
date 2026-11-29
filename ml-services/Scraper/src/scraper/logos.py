"""Connects the scraper to logo_pipeline.py (the original logo script, unchanged).

find_logos(names) -> {name: logo_url}. A name with no logo is left out.
"""
import asyncio
import logging

import aiohttp

from .logo_pipeline import get_company_logo

log = logging.getLogger(__name__)

CONCURRENCY = 8   # same as the script's default
BATCH_SIZE = 8    # companies at a time, the size of the script's demo run

# Logos already found, kept while the server runs.
_cache: dict[str, str] = {}


async def find_logos(names) -> dict[str, str]:
    """Look up each distinct company once."""
    unique = list(dict.fromkeys(n for n in names if n and n.strip()))
    missing = [n for n in unique if n not in _cache]

    if missing:
        sem = asyncio.Semaphore(CONCURRENCY)
        async with aiohttp.ClientSession() as session:
            for i in range(0, len(missing), BATCH_SIZE):
                batch = missing[i:i + BATCH_SIZE]
                results = await asyncio.gather(
                    *(get_company_logo(session, n, sem) for n in batch),
                    return_exceptions=True,   # one failure must not stop the scrape
                )
                for name, res in zip(batch, results):
                    if isinstance(res, BaseException):
                        log.warning("Logo lookup failed for %r: %s: %s",
                                    name, type(res).__name__, res)
                    elif res["logo"]:
                        _cache[name] = res["logo"]

    found = {n: _cache[n] for n in unique if n in _cache}
    log.info("Logos: found %d of %d companies", len(found), len(unique))
    return found