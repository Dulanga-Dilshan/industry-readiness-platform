"""A fake scraper gRPC server that follows the real one's semantics (known keys come back with
is_new=false, empty description, no cluster) and speaks the real jobs.proto."""

from datetime import datetime, timezone

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from grpc_health.v1 import health, health_pb2_grpc

from proto import jobs_pb2 as pb
from proto import jobs_pb2_grpc as pb_grpc


def make_job(i: int, *, cluster="software_engineering", skills=("Python", "SQL"), source="linkedin",
             posted: datetime | None = None, scraped: datetime | None = None, title=None,
             logo="") -> dict:
    return {
        "key": f"{source}:{i}", "source": source, "source_id": str(i), "title": title or f"Job {i}",
        "company": f"Company {i}", "company_logo_url": logo, "location": "Colombo, Sri Lanka", "link": f"https://example.com/{i}",
        "description": f"Description for job {i}", "posted_at": posted, "scraped_at": scraped,
        "cluster": cluster, "confidence": 0.9, "skills": list(skills),
    }


def _ts(dt: datetime) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(dt.astimezone(timezone.utc).replace(tzinfo=None))
    return ts


class FakeScraper(pb_grpc.ScraperServiceServicer):
    def __init__(self) -> None:
        self.catalog: list[dict] = []
        self.errors: dict[str, str] = {}
        self.calls: list[dict] = []
        self.fail_times = 0  # abort the next N calls with UNAVAILABLE
        self.fail_code = grpc.StatusCode.UNAVAILABLE
        self.no_summary = False

    async def ScrapeLatest(self, request, context):
        self.calls.append({"known_keys": set(request.known_keys), "max_age_days": request.max_age_days})
        if self.fail_times > 0:
            self.fail_times -= 1
            await context.abort(self.fail_code, "scraper down")
        known = set(request.known_keys)
        new = 0
        counts: dict[str, int] = {}
        for j in self.catalog:
            is_new = j["key"] not in known
            new += is_new
            counts[j["source"]] = counts.get(j["source"], 0) + 1
            msg = pb.ClassifiedJob(
                key=j["key"], source=j["source"], source_id=j["source_id"], title=j["title"],
                company=j["company"], location=j["location"], link=j["link"], is_new=is_new,
                scraped_at=_ts(j["scraped_at"] or datetime.now(timezone.utc)),
            )
            if is_new:
                msg.description = j["description"]
                msg.company_logo_url = j["company_logo_url"]
                msg.cluster, msg.confidence = j["cluster"], j["confidence"]
                msg.skills.extend(j["skills"])
            if j["posted_at"]:
                msg.posted_at.CopyFrom(_ts(j["posted_at"]))
            yield pb.ScrapeEvent(job=msg)
        if not self.no_summary:
            yield pb.ScrapeEvent(summary=pb.ScrapeSummary(
                total=len(self.catalog), new_jobs=new, counts=counts, errors=self.errors))


async def start_fake_scraper() -> tuple[grpc.aio.Server, FakeScraper, health.HealthServicer, str]:
    server = grpc.aio.server()
    servicer, health_servicer = FakeScraper(), health.HealthServicer()
    pb_grpc.add_ScraperServiceServicer_to_server(servicer, server)
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return server, servicer, health_servicer, f"127.0.0.1:{port}"
