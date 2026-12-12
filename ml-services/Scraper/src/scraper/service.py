"""Runs the scrapers together and merges their results."""
import asyncio
import logging
from time import monotonic
from collections import defaultdict
from dataclasses import dataclass, field

from .config import DEFAULT_SOURCES
from .models import Job, SourceCollectionError
from .scrapers import SCRAPERS
from .sorting import newest

log = logging.getLogger(__name__)


@dataclass
class ScrapeResult:
    jobs: list[Job]                                   # newest first
    counts: dict[str, int] = field(default_factory=dict)   # jobs returned per source
    errors: dict[str, str] = field(default_factory=dict)   # source -> error message
    diagnostics: dict[str, dict] = field(default_factory=dict)


async def _collect(name, kwargs):
    start = monotonic()
    try:
        result = await SCRAPERS[name](**kwargs)
    except Exception as exc:
        result = exc
    return result, round((monotonic() - start) * 1000)


async def scrape_all(sources=None, options=None, limit=None, known_keys=None):
    """Run the chosen scrapers at the same time and merge the jobs.

    sources     names to run (default: config.DEFAULT_SOURCES)
    options     per-source keyword arguments,
                e.g. {"itpro": {"all_pages": True}, "linkedin": {"target_jobs": 300}}
    limit       keep only the N newest jobs overall (default: keep all)
    known_keys  job keys ("source:id") already in the database; scrapers skip
                the description request for them (their description is None,
                so do not overwrite a stored description with None)

    A source that fails is reported in result.errors; the others still return.
    """
    names = list(sources or DEFAULT_SOURCES)
    options = options or {}

    unknown = [n for n in names if n not in SCRAPERS]
    if unknown:
        raise ValueError(f"Unknown source(s): {unknown}. Available: {sorted(SCRAPERS)}")

    known = defaultdict(set)
    for key in known_keys or ():
        source, _, source_id = key.partition(":")
        known[source].add(source_id)

    calls = []
    for name in names:
        kwargs = dict(options.get(name, {}))
        if name in known and "known_ids" not in kwargs:
            kwargs["known_ids"] = known[name]
        calls.append(_collect(name, kwargs))

    results = await asyncio.gather(*calls)

    merged, counts, errors, diagnostics = {}, {}, {}, {}
    for name, (res, elapsed) in zip(names, results):
        if isinstance(res, Exception):
            reason = str(res) if isinstance(res, SourceCollectionError) else type(res).__name__
            errors[name] = reason
            log.error("Source %s failed: %s", name, errors[name])
            diagnostics[name] = {"status": "failed", "elapsed_ms": elapsed, "error_category": reason}
            continue
        counts[name] = len(res)
        duplicates = 0
        for job in res:
            duplicates += job.key in merged
            merged.setdefault(job.key, job)
        issue = getattr(res, "issue", "")
        if issue:
            errors[name] = issue
        invalid = getattr(res, "invalid", 0)
        diagnostics[name] = {
            "status": "partial" if issue or invalid else "success", "elapsed_ms": elapsed,
            "records_observed": len(res) + invalid, "valid_records": len(res) - duplicates,
            "invalid_records": invalid, "duplicate_records": duplicates, "error_category": issue,
            "missing_descriptions": sum(not job.description for job in res
                                        if job.source_id not in known[name] or name not in {"itpro", "linkedin"}),
        }

    return ScrapeResult(jobs=newest(merged.values(), limit), counts=counts, errors=errors, diagnostics=diagnostics)
