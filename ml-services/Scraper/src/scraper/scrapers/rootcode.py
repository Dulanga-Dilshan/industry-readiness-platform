"""Rootcode careers page: JSON API (one company, small and slow-moving)."""
import asyncio
import re
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from ..models import Job, SourceCollectionError, SourceJobs, parse_dt, source_id, text_value

NAME = "rootcode"
API_ENDPOINT = "https://rootcode.ai/api/jobs"
CAREERS_URL = "https://rootcode.ai/careers/"
REQUEST_TIMEOUT = 30

# The API's real posted-date field, if it has one (check list(job.keys())).
# While None, posted_at stays empty and these jobs sort last.
DATE_FIELD = None


def generate_job_url(text, job_id):
    text = text.lower().replace("/", "-")
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s-]+", "-", text)
    return f"{CAREERS_URL}{text.strip('-')}-{quote(str(job_id), safe='')}"


def clean_description(html):
    soup = BeautifulSoup(text_value(html) or "", "html.parser")
    for element in soup.select("script, style"):
        element.decompose()
    text = soup.get_text(separator="\n").strip()
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _fetch_raw():
    r = requests.get(API_ENDPOINT, timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    result = r.json()["results"]
    if not isinstance(result, list):
        raise SourceCollectionError("rootcode_invalid_listing")
    return result


async def fetch(known_ids=None):
    """known_ids is accepted for a uniform interface but unused."""
    try:
        raw = await asyncio.to_thread(_fetch_raw)
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise SourceCollectionError("rootcode_listing_unavailable") from None
    rows = [j for j in raw if isinstance(j, dict) and source_id(j.get("id"))
            and text_value(j.get("position_name"))]
    return SourceJobs([
        Job(
            source=NAME,
            source_id=source_id(j["id"]),
            title=j["position_name"],
            company="Rootcode",
            location=text_value(j.get("location_display")),
            link=generate_job_url(j["position_name"], j["id"]),
            description=clean_description(j.get("description")),
            posted_at=parse_dt(j.get(DATE_FIELD)) if DATE_FIELD else None,
        )
        for j in rows
    ], invalid=len(raw) - len(rows))
