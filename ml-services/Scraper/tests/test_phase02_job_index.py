import asyncio

import grpc
import pytest

from grpc_server import config, job_index
from grpc_server.proto import jobs_pb2 as pb, jobs_pb2_grpc as rpc
from grpc_server.services import job_service
from scraper import Job
from scraper import service
from test_grpc_roundtrip import with_server


class FakeIndex(rpc.JobIndexServiceServicer):
    def __init__(self, rows, collected=None, slow=False):
        self.rows = rows
        self.collected = collected
        self.slow = slow
        self.requests = []

    async def ListJobIndex(self, request, context):
        if self.collected is not None:
            assert self.collected
        if dict(context.invocation_metadata()).get("x-service-secret") != "test-only":
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "test authentication")
        self.requests.append(request.after_key)
        if self.slow:
            await asyncio.sleep(2)
        rows = [(key, title) for key, title in self.rows if key > request.after_key]
        page = rows[:request.page_size]
        return pb.JobIndexPage(entries=[pb.JobIndexEntry(key=k, title=t) for k, t in page],
                               next_after_key=page[-1][0] if len(rows) > len(page) else "")


async def serve_index(fake, action):
    server = grpc.aio.server()
    rpc.add_JobIndexServiceServicer_to_server(fake, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        return await action(f"127.0.0.1:{port}")
    finally:
        await server.stop(0)


def test_post_collection_hints_stream_without_dropping_known_or_same_title_jobs(monkeypatch):
    collected = []

    async def adapter(**kwargs):
        assert kwargs["known_ids"] == {"1"}
        collected.append(True)
        return [Job("sample", "1", title="DevOps Engineer", company="A", description="Retained description"),
                Job("sample", "2", title="DevOps Engineer", company="B", description="Docker required")]

    fake = FakeIndex([("other:0", "DevOps engineer"), ("sample:1", "DevOps engineer")], collected)
    monkeypatch.setitem(service.SCRAPERS, "sample", adapter)
    monkeypatch.setattr(job_index, "PAGE_SIZE", 1)

    async def action(target):
        monkeypatch.setattr(config, "JOB_INDEX_TARGET", target)
        monkeypatch.setattr(config, "JOB_INDEX_SECRET", "test-only")

        async def collect(channel):
            stub = rpc.ScraperServiceStub(channel)
            return [event async for event in stub.ScrapeLatest(pb.ScrapeLatestRequest(
                sources=["sample"], known_keys=["sample:1"], use_job_index=True), timeout=4)]

        return await with_server(collect)

    events = asyncio.run(serve_index(fake, action))
    assert fake.requests == ["", "other:0"]
    rows = {e.job.key: e.job for e in events[:-1]}
    assert set(rows) == {"sample:1", "sample:2"}
    assert not rows["sample:1"].is_new and rows["sample:1"].description == "Retained description"
    assert list(rows["sample:1"].duplicate_candidate_keys) == ["sample:1", "other:0"]
    assert rows["sample:2"].is_new and rows["sample:2"].evidence.skills[0].context == "mandatory"
    assert events[-1].summary.job_index_status == "complete"
    assert events[-1].summary.taxonomy_version == "1.0.0"


@pytest.mark.parametrize(("secret", "slow", "result"), [
    ("test-only", False, "complete"), ("wrong", False, "degraded"), ("test-only", True, "degraded"),
])
def test_empty_authentication_and_timeout(secret, slow, result):
    async def action(target):
        return await job_index.fetch_index(target, secret, timeout=0.25)
    assert asyncio.run(serve_index(FakeIndex([], slow=slow), action)) == ({}, result)


def test_unavailable_index_and_near_title_candidates():
    class Unavailable(rpc.JobIndexServiceServicer):
        async def ListJobIndex(self, request, context):
            await context.abort(grpc.StatusCode.UNAVAILABLE, "test outage")

    async def action(target):
        return await job_index.fetch_index(target, "test-only")

    assert asyncio.run(serve_index(Unavailable(), action)) == ({}, "degraded")
    hints = job_index.candidate_hints([Job("a", "2", title="Senior Cloud Security Engineer")], {
        "b:1": "Cloud Security Engineer", "c:1": "Sales Associate",
    })
    assert hints == {"a:2": ("b:1",)}


def test_degraded_lookup_preserves_collection_and_classification(monkeypatch):
    async def adapter(**kwargs):
        return [Job("sample", "1", title="DevOps Engineer", description="Docker")]

    async def index():
        raise RuntimeError("test failure")

    monkeypatch.setitem(service.SCRAPERS, "sample", adapter)
    monkeypatch.setattr(job_service, "current_index", index)
    result = asyncio.run(job_service.scrape_latest(sources=["sample"], use_job_index=True))
    assert result.job_index_status == "degraded" and result.new_count == 1
    assert result.jobs[0].classification.skills == ("Docker",)
