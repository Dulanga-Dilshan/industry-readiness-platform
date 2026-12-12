import asyncio

import pytest

from scraper import service
from scraper.models import Job, SourceCollectionError
from scraper.scrapers import itpro, linkedin, rooster, rootcode


def test_itpro_preserves_description_and_validates_relative_detail_links():
    assert itpro.parse_description('<section id="job-description"><p>Build APIs in Python.</p></section>') == "Build APIs in Python."
    assert itpro.parse_description('<section id="job-description"><h2>Job Description</h2><p>Test APIs.</p></section>') == "Test APIs."
    assert itpro.parse_description("<html></html>") is None
    cards = itpro.parse_cards('''<article class="job-card" id="9">
        <a class="jcl" href="/job/9/example"></a><h2 class="jc-title">Engineer</h2></article>
        <article class="job-card"><a class="jcl" href="javascript:void(0)"></a></article>''')
    assert cards[0]["link"] == "https://itpro.lk/job/9/example"
    assert cards[1]["link"] is None and cards[1]["id"] is None


def test_linkedin_stops_repeated_pages_and_preserves_filter(monkeypatch):
    page = '''<li><div data-entity-urn="urn:li:jobPosting:123456">
      <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/123456?tracking=1"></a>
      <h3 class="base-search-card__title">Engineer</h3>
      <time datetime="2000-01-01"></time></div></li>'''
    requests = []

    async def fake(session, sem, url, params):
        requests.append(params)
        return page

    monkeypatch.setattr(linkedin, "fetch_text", fake)
    from datetime import date
    found = {}
    asyncio.run(linkedin.search_keyword(None, None, "DevOps", found, date(2026, 1, 1), 3, 10, "1,2", "DD", 800))
    assert len(requests) == 2 and found == {}
    assert requests[0]["f_TPR"] == "r259200" and requests[0]["f_E"] == "1,2"
    assert linkedin.parse_search_page(page)[0]["link"] == "https://www.linkedin.com/jobs/view/123456"


def test_rooster_repeat_loop_and_malformed_json_are_bounded(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"body": {"count": 100, "data": [{"id": 1, "title": "Engineer"}, None]}}

    seen_pages = []

    def fake(*args, **kwargs):
        seen_pages.append(kwargs["json"]["page"])
        return Response()

    monkeypatch.setattr(rooster.requests, "post", fake)
    rows = rooster._fetch_raw(("internship",), "Sri Lanka")
    assert len(rows) == 1 and seen_pages == [1, 2] and rows.issue == "rooster_no_pagination_progress"
    monkeypatch.setattr(Response, "json", lambda self: {"body": {"data": None}})
    with pytest.raises(SourceCollectionError):
        rooster._fetch_raw((), "Sri Lanka")


def test_rootcode_malformed_fields_and_id_encoding(monkeypatch):
    monkeypatch.setattr(rootcode, "_fetch_raw", lambda: [None, {"id": 0}, {
        "id": "a/b", "position_name": "DevOps", "description": {"wrong": "shape"}, "location_display": [],
    }])
    jobs = asyncio.run(rootcode.fetch())
    assert jobs.invalid == 2 and len(jobs) == 1
    assert jobs[0].link.endswith("devops-a%2Fb") and jobs[0].location is None


def test_empty_and_timeout_are_distinct_and_duplicate_keys_are_counted(monkeypatch):
    async def empty(**kwargs):
        return []

    async def timeout(**kwargs):
        raise asyncio.TimeoutError("private request details")

    async def repeats(**kwargs):
        return [Job("fixture", "1"), Job("fixture", "1")]

    monkeypatch.setattr(service, "SCRAPERS", {"empty": empty, "timeout": timeout, "fixture": repeats})
    result = asyncio.run(service.scrape_all(sources=["empty", "timeout", "fixture"]))
    assert result.diagnostics["empty"]["status"] == "success"
    assert result.diagnostics["fixture"]["duplicate_records"] == 1
    assert result.errors == {"timeout": "TimeoutError"}


def test_sources_start_concurrently(monkeypatch):
    async def run():
        started = set()
        ready = asyncio.Event()

        def adapter(name):
            async def collect(**kwargs):
                started.add(name)
                if len(started) == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), timeout=1)
                return [Job(name, "1")]
            return collect

        monkeypatch.setattr(service, "SCRAPERS", {name: adapter(name) for name in ("a", "b")})
        return await service.scrape_all(sources=["a", "b"])

    result = asyncio.run(run())
    assert result.counts == {"a": 1, "b": 1} and not result.errors
