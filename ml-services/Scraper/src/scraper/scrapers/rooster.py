"""Rooster (rooster.jobs): JSON API. Internship listings in Sri Lanka, ICT only."""
import asyncio

import requests

from ..models import Job, SourceCollectionError, SourceJobs, parse_dt, source_id, text_value

NAME = "rooster"
API_URL = "https://api.rooster.jobs/jobSearch/jobs/search"
PAGE_LIMIT = 100
ICT_CLASS = "Information & Communication Technology"
REQUEST_TIMEOUT = 30

# TODO: the job page URL pattern is not known yet. Open a job on rooster.jobs,
# copy its address and replace the id part with {id}. While this is None the
# link field stays empty (a guessed link would send users to a dead page).
LINK_TEMPLATE = None


def _fetch_raw(job_types, country):
    """Blocking: read every result page. Runs in a worker thread."""
    jobs, page, seen, invalid, issue = [], 1, set(), 0, ""
    while True:
        payload = {
            "query": [],
            "limit": PAGE_LIMIT,
            "page": page,
            "filters": {"jobTypes": list(job_types), "country": country},
        }
        try:
            r = requests.post(API_URL, json=payload, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            body = r.json()["body"]
            records = body["data"]
            count = body["count"]
            if not isinstance(records, list) or type(count) is not int or count < 0:
                raise ValueError("invalid page")
        except (requests.RequestException, KeyError, TypeError, ValueError):
            if page == 1:
                raise SourceCollectionError("rooster_listing_unavailable") from None
            issue = "rooster_listing_partial"
            break
        if not records:
            break
        before = len(seen)
        for record in records:
            identifier = source_id(record.get("id")) if isinstance(record, dict) else None
            if not identifier or not text_value(record.get("title")):
                invalid += 1
            elif identifier not in seen:
                seen.add(identifier)
                jobs.append(record)
        if len(seen) >= count:
            break
        if len(seen) == before:
            issue = "rooster_no_pagination_progress"
            break
        page += 1
    return SourceJobs(jobs, issue=issue, invalid=invalid)


def _to_job(raw):
    return Job(
        source=NAME,
        source_id=source_id(raw["id"]),
        title=text_value(raw.get("title")),
        company=text_value(raw.get("company_name")),
        location=text_value(raw.get("location")),
        link=LINK_TEMPLATE.format(id=raw["id"]) if LINK_TEMPLATE else None,
        description=text_value(raw.get("description")),
        posted_at=parse_dt(raw.get("created_at")),  # no timezone in the API: assumed UTC
    )


async def fetch(job_types=("internship",), country="Sri Lanka", ict_only=True, known_ids=None):
    """known_ids is accepted for a uniform interface but unused: the listing
    already contains the description, so there is no extra request to skip."""
    raw = await asyncio.to_thread(_fetch_raw, job_types, country)
    return SourceJobs([
        _to_job(j)
        for j in raw
        if "Sri Lanka" in (text_value(j.get("location")) or "")
        and (not ict_only or j.get("class") == ICT_CLASS)
    ], issue=raw.issue, invalid=raw.invalid)
