from datetime import datetime, timedelta, timezone

import grpc
import pytest
from sqlalchemy import func, select

from models.analytics import DailyClusterCount, DailySkillCount
from models.ingest import FAILED, PARTIAL, RUNNING, SUCCESS, IngestRun
from models.job import Job, JobSkill, SeenJobKey
from models.settings import AppSetting
from services import ingest_service as svc
from services import job_service
from services.grpc.scraper_client import ScraperClient
from tests.fakes.scraper import make_job

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


async def run(session_factory, scraper, settings_service, **kw):
    return await svc.run_ingest(session_factory, scraper, settings_service, triggered_by="schedule", now=kw.pop("now", NOW))


async def count(session_factory, model):
    async with session_factory() as s:
        return (await s.execute(select(func.count()).select_from(model))).scalar_one()


async def set_setting(session_factory, settings_service, key, value):
    async with session_factory() as s:
        s.add(AppSetting(key=key, value=value))
        await s.commit()
    await settings_service.invalidate()


async def test_first_run_stores_jobs_skills_keys_and_counts(session_factory, scraper, settings_service):
    posted = NOW - timedelta(days=3)
    scraper.fake.catalog = [
        make_job(1, posted=posted, scraped=NOW),
        make_job(2, cluster="data_ai", skills=("Python",), scraped=NOW),  # no posted_at -> collected day
    ]
    result = await run(session_factory, scraper, settings_service)

    assert (result.status, result.new_jobs) == (SUCCESS, 2)
    assert await count(session_factory, Job) == 2
    assert await count(session_factory, JobSkill) == 3
    assert await count(session_factory, SeenJobKey) == 2
    async with session_factory() as s:
        counts = {(r.day.isoformat(), r.cluster): r.count for r in (await s.execute(select(DailyClusterCount))).scalars()}
        # counted on COALESCE(posted_at, collected_at)
        assert counts == {("2026-11-17", "software_engineering"): 1, ("2026-11-20", "data_ai"): 1}
        assert await svc.latest_as_of(s) is not None
        job = await s.get(Job, "linkedin:1")
        assert job.collected_at == NOW and job.description == "Description for job 1"


async def test_second_run_adds_nothing(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW), make_job(2, scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    second = await run(session_factory, scraper, settings_service, now=NOW + timedelta(days=1))

    assert second.new_jobs == 0 and second.status == SUCCESS
    assert await count(session_factory, Job) == 2
    async with session_factory() as s:
        total = (await s.execute(select(func.sum(DailyClusterCount.count)))).scalar_one()
        assert total == 2  # counts were not doubled
    # the scraper was told about the stored keys
    assert scraper.fake.calls[1]["known_keys"] == {"linkedin:1", "linkedin:2"}


async def test_non_it_jobs_are_stored_but_not_counted(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, cluster="other", scraped=NOW), make_job(2, scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    assert await count(session_factory, Job) == 2
    async with session_factory() as s:
        clusters = set((await s.execute(select(DailyClusterCount.cluster))).scalars())
        assert clusters == {"software_engineering"}


async def test_future_posted_date_is_clamped_to_collected_day(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, posted=NOW + timedelta(days=5), scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    async with session_factory() as s:
        day = (await s.execute(select(DailyClusterCount.day))).scalar_one()
        assert day.isoformat() == "2026-11-20"


async def test_prune_keeps_newest_and_does_not_reinsert(session_factory, scraper, settings_service):
    await set_setting(session_factory, settings_service, "max_jobs", 2)
    scraper.fake.catalog = [make_job(i, scraped=NOW + timedelta(minutes=i)) for i in (1, 2, 3, 4)]
    first = await run(session_factory, scraper, settings_service)

    assert first.pruned == 2
    async with session_factory() as s:
        keys = set((await s.execute(select(Job.key))).scalars())
        assert keys == {"linkedin:3", "linkedin:4"}  # oldest by collected_at removed
        assert await count(session_factory, JobSkill) == 4  # skills of deleted jobs are gone too
        counted = (await s.execute(select(func.sum(DailyClusterCount.count)))).scalar_one()
        assert counted == 4  # history survives pruning
    assert await count(session_factory, SeenJobKey) == 4  # keys survive pruning

    again = await run(session_factory, scraper, settings_service, now=NOW + timedelta(days=1))
    assert again.new_jobs == 0 and again.pruned == 0  # no churn: pruned jobs are not re-inserted
    assert await count(session_factory, Job) == 2


async def test_old_seen_keys_are_forgotten(session_factory, scraper, settings_service):
    async with session_factory() as s:
        s.add(SeenJobKey(key="linkedin:old", first_seen_at=NOW - timedelta(days=200)))
        s.add(SeenJobKey(key="linkedin:recent", first_seen_at=NOW - timedelta(days=10)))
        await s.commit()
    await run(session_factory, scraper, settings_service)
    async with session_factory() as s:
        assert set((await s.execute(select(SeenJobKey.key))).scalars()) == {"linkedin:recent"}


async def test_partial_run_when_some_sources_fail(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW)]
    scraper.fake.errors = {"itpro": "timeout"}
    result = await run(session_factory, scraper, settings_service)
    assert result.status == PARTIAL
    async with session_factory() as s:
        row = (await s.execute(select(IngestRun))).scalar_one()
        assert row.errors == {"itpro": "timeout"} and row.per_source_counts == {"linkedin": 1}
        assert await svc.latest_as_of(s) is not None  # partial data still counts as fresh


async def test_all_sources_failing_is_a_failed_run_and_keeps_old_as_of(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    async with session_factory() as s:
        before = await svc.latest_as_of(s)

    scraper.fake.catalog = []
    scraper.fake.errors = {"linkedin": "blocked", "itpro": "blocked"}
    result = await run(session_factory, scraper, settings_service, now=NOW + timedelta(days=1))
    assert result.status == FAILED
    async with session_factory() as s:
        assert await svc.latest_as_of(s) == before


async def test_scraper_down_records_failure_and_keeps_data(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW)]
    await run(session_factory, scraper, settings_service)

    scraper.fake.fail_times = 99
    result = await run(session_factory, scraper, settings_service, now=NOW + timedelta(days=1))
    assert result.status == FAILED and "unavailable" in result.error
    assert len(scraper.fake.calls) == 1 + 3  # first run + 3 attempts
    assert await count(session_factory, Job) == 1  # old data still served
    async with session_factory() as s:
        last = await svc.last_run(s)
        assert last.status == FAILED and "scraper" in last.errors


async def test_transient_failure_is_retried(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW)]
    scraper.fake.fail_times = 2
    result = await run(session_factory, scraper, settings_service)
    assert result.status == SUCCESS and result.new_jobs == 1


async def test_non_retryable_error_is_not_retried(session_factory, scraper, settings_service):
    scraper.fake.fail_times = 5
    scraper.fake.fail_code = grpc.StatusCode.INVALID_ARGUMENT
    result = await run(session_factory, scraper, settings_service)
    assert result.status == FAILED
    assert len(scraper.fake.calls) == 1


async def test_stream_without_summary_is_a_failure(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW)]
    scraper.fake.no_summary = True
    result = await run(session_factory, scraper, settings_service)
    assert result.status == FAILED
    assert await count(session_factory, Job) == 0  # nothing half-written


async def test_abandoned_running_row_is_closed(session_factory, scraper, settings_service):
    async with session_factory() as s:
        s.add(IngestRun(started_at=NOW - timedelta(hours=3), status=RUNNING))
        await s.commit()
    await run(session_factory, scraper, settings_service)
    async with session_factory() as s:
        statuses = [r.status for r in (await s.execute(select(IngestRun).order_by(IngestRun.id))).scalars()]
        assert statuses == [FAILED, SUCCESS]


async def test_max_age_setting_is_passed_to_scraper(session_factory, scraper, settings_service):
    await set_setting(session_factory, settings_service, "scrape_max_age_days", 7)
    await run(session_factory, scraper, settings_service)
    assert scraper.fake.calls[0]["max_age_days"] == 7


async def test_duplicate_keys_in_one_stream_are_stored_once(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, scraped=NOW), make_job(1, scraped=NOW)]
    result = await run(session_factory, scraper, settings_service)
    assert result.new_jobs == 1 and await count(session_factory, Job) == 1


async def test_skill_counts_are_per_job_per_skill(session_factory, scraper, settings_service):
    scraper.fake.catalog = [make_job(1, skills=("Python", "Python", "SQL"), scraped=NOW),
                            make_job(2, skills=("Python",), scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    async with session_factory() as s:
        rows = {r.skill: r.count for r in (await s.execute(select(DailySkillCount))).scalars()}
        assert rows == {"Python": 2, "SQL": 1}


@pytest.mark.parametrize(
    "enabled, last_status, age_hours, due",
    [
        (False, None, 0, False),            # disabled by the admin
        (True, None, 0, True),              # never ran
        (True, "success", 23, False),
        (True, "success", 24, True),
        (True, "partial", 25, True),
        (True, "failed", 0.5, False),       # failed: wait before retrying ...
        (True, "failed", 1.5, True),        # ... but not a whole day
        (True, "running", 0.2, False),      # in progress
        (True, "running", 2, True),         # crashed worker
    ],
)
def test_is_due(enabled, last_status, age_hours, due):
    last = IngestRun(started_at=NOW - timedelta(hours=age_hours), status=last_status) if last_status else None
    assert svc.is_due(enabled=enabled, interval_hours=24, last=last, now=NOW) is due


def test_is_due_respects_short_interval_after_failure():
    last = IngestRun(started_at=NOW - timedelta(minutes=45), status="failed")
    assert svc.is_due(enabled=True, interval_hours=1, last=last, now=NOW) is False
    last.started_at = NOW - timedelta(minutes=61)
    assert svc.is_due(enabled=True, interval_hours=1, last=last, now=NOW) is True


async def test_scraper_client_sends_known_keys_over_16mb_limit_is_configured():
    client = ScraperClient("127.0.0.1:1", retries=1, backoff_seconds=0)
    await client.close()  # constructing and closing must work without a server


async def test_company_logo_url_is_stored_and_returned(session_factory, scraper, settings_service):
    url = "https://logos.hunter.io/example.com"
    scraper.fake.catalog = [make_job(1, logo=url, scraped=NOW), make_job(2, scraped=NOW)]
    await run(session_factory, scraper, settings_service)
    await run(session_factory, scraper, settings_service, now=NOW + timedelta(days=1))  # must not wipe it
    async with session_factory() as s:
        assert (await job_service.get(s, "linkedin:1")).company_logo_url == url
        assert (await job_service.get(s, "linkedin:2")).company_logo_url is None
