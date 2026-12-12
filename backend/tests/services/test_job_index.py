from datetime import datetime, timezone
from pathlib import Path

import grpc
import pytest

from models.job import Job
from proto import jobs_pb2 as pb, jobs_pb2_grpc as rpc
from services.grpc.job_index_server import JobIndexServicer
from services.grpc.scraper_client import ScraperClient


def test_job_contract_copies_and_legacy_numbers_match():
    root = Path(__file__).resolve().parents[3]
    primary = root / "backend/src/proto/jobs.proto"
    scraper = root / "ml-services/Scraper/src/grpc_server/proto/jobs.proto"
    assert primary.read_text() == scraper.read_text()
    assert pb.ScrapeLatestRequest.DESCRIPTOR.fields_by_name["known_keys"].number == 2
    assert pb.ClassifiedJob.DESCRIPTOR.fields_by_name["description"].number == 8
    assert [field.name for field in pb.JobIndexEntry.DESCRIPTOR.fields] == ["key", "title"]


async def test_reverse_index_while_worker_awaits_collection(session_factory):
    async with session_factory() as db:
        for key in ("a:1", "b:1"):
            db.add(Job(key=key, source=key[0], source_id="1", title="Engineer",
                       description="Internal description", collected_at=datetime.now(timezone.utc)))
        await db.commit()

    index = grpc.aio.server()
    rpc.add_JobIndexServiceServicer_to_server(JobIndexServicer(session_factory, "test-only"), index)
    index_port = index.add_insecure_port("127.0.0.1:0")
    await index.start()

    class Collect(rpc.ScraperServiceServicer):
        async def ScrapeLatest(self, request, context):
            assert request.use_job_index and list(request.known_keys) == ["a:1"]
            async with grpc.aio.insecure_channel(f"127.0.0.1:{index_port}") as channel:
                stub = rpc.JobIndexServiceStub(channel)
                with pytest.raises(grpc.aio.AioRpcError) as error:
                    await stub.ListJobIndex(pb.JobIndexRequest(), timeout=1)
                assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED
                auth = (("x-service-secret", "test-only"),)
                first = await stub.ListJobIndex(pb.JobIndexRequest(page_size=1), metadata=auth, timeout=1)
                assert [(entry.key, entry.title) for entry in first.entries] == [("a:1", "Engineer")]
                second = await stub.ListJobIndex(pb.JobIndexRequest(after_key=first.next_after_key, page_size=1),
                                                 metadata=auth, timeout=1)
                assert [entry.key for entry in second.entries] == ["b:1"] and not second.next_after_key
                with pytest.raises(grpc.aio.AioRpcError) as oversized:
                    await stub.ListJobIndex(pb.JobIndexRequest(page_size=1000), metadata=auth, timeout=1)
                assert oversized.value.code() == grpc.StatusCode.INVALID_ARGUMENT
            yield pb.ScrapeEvent(job=pb.ClassifiedJob(key="c:1", is_new=True, duplicate_candidate_keys=["b:1"],
                                                    evidence=pb.ProcessingEvidence(relevance="it")))
            yield pb.ScrapeEvent(summary=pb.ScrapeSummary(total=1, job_index_status="complete"))

    scraper = grpc.aio.server()
    rpc.add_ScraperServiceServicer_to_server(Collect(), scraper)
    scraper_port = scraper.add_insecure_port("127.0.0.1:0")
    await scraper.start()
    client = ScraperClient(f"127.0.0.1:{scraper_port}", use_job_index=True, retries=1)
    try:
        jobs, summary = await client.scrape_latest(["a:1"], timeout=4)
        assert jobs[0].duplicate_candidate_keys == ("b:1",)
        assert jobs[0].evidence == {"relevance": "it"}
        assert summary.job_index_status == "complete"
    finally:
        await client.close()
        await scraper.stop(0)
        await index.stop(0)
