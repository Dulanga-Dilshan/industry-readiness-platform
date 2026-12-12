"""Scraper gRPC client. The scraper has no auth (private network only).

`scrape_latest` returns plain dataclasses so the ingest code and its tests never touch protobuf.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import grpc
from google.protobuf.json_format import MessageToDict
from grpc_health.v1 import health_pb2, health_pb2_grpc

from proto import jobs_pb2, jobs_pb2_grpc

log = logging.getLogger(__name__)

RETRYABLE = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}
MAX_MESSAGE_BYTES = 16 * 1024 * 1024  # same limit as the scraper server


@dataclass
class ScrapedJob:
    key: str
    source: str
    source_id: str
    title: str
    company: str
    location: str
    link: str
    description: str
    posted_at: datetime | None
    scraped_at: datetime | None
    is_new: bool
    cluster: str
    confidence: float
    skills: list[str] = field(default_factory=list)
    company_logo_url: str = ""
    duplicate_candidate_keys: tuple[str, ...] = ()
    evidence: dict | None = None


@dataclass
class ScrapeSummary:
    total: int = 0
    new_jobs: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    job_index_status: str = ""
    diagnostics: dict[str, dict] = field(default_factory=dict)
    taxonomy_version: str = ""
    taxonomy_fingerprint: str = ""
    classifier_version: str = ""
    extraction_version: str = ""


def _ts(msg, field_name: str) -> datetime | None:
    if not msg.HasField(field_name):
        return None
    return getattr(msg, field_name).ToDatetime(tzinfo=timezone.utc)


def _job(msg: jobs_pb2.ClassifiedJob) -> ScrapedJob:
    return ScrapedJob(
        key=msg.key, source=msg.source, source_id=msg.source_id, title=msg.title,
        company=msg.company, location=msg.location, link=msg.link, description=msg.description,
        posted_at=_ts(msg, "posted_at"), scraped_at=_ts(msg, "scraped_at"), is_new=msg.is_new,
        cluster=msg.cluster, confidence=msg.confidence, skills=list(msg.skills),
        company_logo_url=msg.company_logo_url,
        duplicate_candidate_keys=tuple(msg.duplicate_candidate_keys),
        evidence=MessageToDict(msg.evidence, preserving_proto_field_name=True) if msg.HasField("evidence") else None,
    )


class ScraperUnavailable(Exception):
    """The scraper could not be reached or did not finish, after retries."""


class ScraperClient:
    def __init__(self, target: str, *, retries: int = 3, backoff_seconds: float = 2.0,
                 use_job_index: bool = False) -> None:
        self._channel = grpc.aio.insecure_channel(
            target,
            options=[
                ("grpc.max_send_message_length", MAX_MESSAGE_BYTES),
                ("grpc.max_receive_message_length", MAX_MESSAGE_BYTES),
            ],
        )
        self._stub = jobs_pb2_grpc.ScraperServiceStub(self._channel)
        self._health = health_pb2_grpc.HealthStub(self._channel)
        self._retries = retries
        self._backoff = backoff_seconds
        self._use_job_index = use_job_index

    async def close(self) -> None:
        await self._channel.close()

    async def check_health(self, timeout: float) -> None:
        """Raises if the scraper is not SERVING (standard grpc.health.v1)."""
        resp = await self._health.Check(health_pb2.HealthCheckRequest(service=""), timeout=timeout)
        if resp.status != health_pb2.HealthCheckResponse.SERVING:
            name = health_pb2.HealthCheckResponse.ServingStatus.Name(resp.status)
            raise RuntimeError(f"scraper status {name}")

    async def scrape_latest(
        self,
        known_keys: list[str],
        *,
        max_age_days: int = 0,
        sources: list[str] | None = None,
        limit: int = 0,
        timeout: float = 900.0,
    ) -> tuple[list[ScrapedJob], ScrapeSummary]:
        """Run ScrapeLatest, retrying the whole call (UNAVAILABLE / DEADLINE_EXCEEDED only)."""
        last: Exception | None = None
        for attempt in range(1, self._retries + 1):
            try:
                return await self._scrape_once(known_keys, max_age_days, sources, limit, timeout)
            except grpc.aio.AioRpcError as exc:
                last = exc
                if exc.code() not in RETRYABLE:
                    raise ScraperUnavailable(f"scraper error {exc.code().name}: {exc.details()}") from exc
                log.warning("scrape attempt %d/%d failed: %s", attempt, self._retries, exc.code().name)
            except ScraperUnavailable as exc:  # stream ended without a summary
                last = exc
                log.warning("scrape attempt %d/%d failed: %s", attempt, self._retries, exc)
            if attempt < self._retries:
                await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
        raise ScraperUnavailable(f"scraper unavailable after {self._retries} attempts: {last}")

    async def _scrape_once(self, known_keys, max_age_days, sources, limit, timeout):
        request = jobs_pb2.ScrapeLatestRequest(
            sources=sources or [], known_keys=known_keys, limit=limit, max_age_days=max_age_days,
            use_job_index=self._use_job_index,
        )
        jobs: list[ScrapedJob] = []
        summary: ScrapeSummary | None = None
        async for event in self._stub.ScrapeLatest(request, timeout=timeout):
            kind = event.WhichOneof("event")
            if kind == "job":
                jobs.append(_job(event.job))
            elif kind == "summary":
                s = event.summary
                summary = ScrapeSummary(
                    s.total, s.new_jobs, dict(s.counts), dict(s.errors), s.job_index_status,
                    {name: MessageToDict(data, preserving_proto_field_name=True)
                     for name, data in s.diagnostics.items()}, s.taxonomy_version, s.taxonomy_fingerprint,
                    s.classifier_version, s.extraction_version,
                )
                if self._use_job_index:
                    if s.job_index_status == "complete":
                        log.info("Advisory job index complete: %d of %d jobs had hints",
                                 sum(bool(job.duplicate_candidate_keys) for job in jobs), len(jobs))
                    else:
                        log.warning("Advisory job index status: %s", s.job_index_status or "unsupported by scraper")
        if summary is None:
            raise ScraperUnavailable("stream ended without a summary")
        return jobs, summary
