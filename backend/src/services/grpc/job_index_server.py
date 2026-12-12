"""Bounded read-only job metadata for Scraper's advisory matching."""

import grpc
from sqlalchemy import select

from core.security import secrets_match
from models.job import Job
from proto import jobs_pb2 as pb, jobs_pb2_grpc as rpc

MAX_PAGE = 150  # worst-case UTF-8 keys and titles fit within 512 KiB


class JobIndexServicer(rpc.JobIndexServiceServicer):
    def __init__(self, session_factory, secret: str):
        self.session_factory = session_factory
        self.secret = secret

    async def ListJobIndex(self, request, context):
        provided = [item.value for item in context.invocation_metadata() if item.key == "x-service-secret"]
        if not self.secret or len(provided) != 1 or not secrets_match(provided[0], self.secret):
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid job index credential")
        limit = request.page_size or MAX_PAGE
        if limit > MAX_PAGE or len(request.after_key) > 200 or "\x00" in request.after_key:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "invalid job index page")
        query = (select(Job.key, Job.title).where(Job.key > request.after_key)
                 .order_by(Job.key).limit(limit + 1))
        async with self.session_factory() as session:
            rows = (await session.execute(query)).all()
        entries = [pb.JobIndexEntry(key=key, title=title) for key, title in rows[:limit]]
        return pb.JobIndexPage(entries=entries, next_after_key=entries[-1].key if len(rows) > limit else "")
