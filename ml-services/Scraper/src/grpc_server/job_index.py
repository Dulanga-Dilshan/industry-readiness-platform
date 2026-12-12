"""Read the post-collection index without affecting job eligibility."""

import asyncio
import math
import re
from collections import defaultdict

import grpc

from classifier.taxonomy.runtime import key as normalize

from . import config
from .proto import jobs_pb2 as pb, jobs_pb2_grpc as rpc

MAX_ROWS = 5000
PAGE_SIZE = 150
MAX_HINTS = 10
MAX_COMPARISONS = 20
RETRYABLE = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}


async def fetch_index(target: str, secret: str, *, timeout: float = 10) -> tuple[dict[str, str], str]:
    if not target or not secret or any(not 33 <= ord(char) <= 126 for char in secret):
        return {}, "degraded"
    entries: dict[str, str] = {}

    async def collect():
        cursor = ""
        async with grpc.aio.insecure_channel(target, options=[("grpc.max_receive_message_length", 512 * 1024)]) as channel:
            stub = rpc.JobIndexServiceStub(channel)
            for _ in range(math.ceil(MAX_ROWS / PAGE_SIZE)):
                size = min(MAX_ROWS - len(entries), PAGE_SIZE)
                request = pb.JobIndexRequest(after_key=cursor, page_size=size)
                for attempt in range(2):
                    try:
                        page = await stub.ListJobIndex(request, timeout=2, metadata=(("x-service-secret", secret),))
                        break
                    except grpc.aio.AioRpcError as exc:
                        if attempt or exc.code() not in RETRYABLE:
                            return "degraded"
                        await asyncio.sleep(0.15)
                keys = [row.key for row in page.entries]
                if (len(keys) > size or len(keys) != len(set(keys)) or any(not key or key in entries for key in keys)
                        or (page.next_after_key and (not keys or page.next_after_key != keys[-1]))):
                    return "degraded"
                entries.update((row.key, row.title) for row in page.entries)
                if not page.next_after_key:
                    return "complete"
                cursor = page.next_after_key
            return "truncated"

    try:
        return entries, await asyncio.wait_for(collect(), timeout)
    except (asyncio.TimeoutError, ValueError):
        return entries, "degraded"


async def current_index():
    return await fetch_index(config.JOB_INDEX_TARGET, config.JOB_INDEX_SECRET)


def _title(value):
    return " ".join(re.findall(r"[\w+#]+", normalize(value or "")))


def candidate_hints(jobs, entries: dict[str, str]) -> dict[str, tuple[str, ...]]:
    by_title = defaultdict(list)
    by_token = defaultdict(list)
    tokens_by_key = {}
    for identifier, value in sorted(entries.items()):
        title = _title(value)
        if not title:
            continue
        by_title[title].append(identifier)
        tokens_by_key[identifier] = set(title.split())
        for token in tokens_by_key[identifier]:
            if len(token) > 2:
                by_token[token].append(identifier)

    output = {}
    for job in jobs:
        title = _title(job.title)
        direct = [job.key] if job.key in entries else []
        direct.extend(i for i in by_title[title][:MAX_HINTS] if i != job.key)
        if len(direct) >= MAX_HINTS or not title:
            output[job.key] = tuple(direct[:MAX_HINTS])
            continue
        tokens = set(title.split())
        shortlist = {}
        for token in sorted(tokens & by_token.keys(), key=lambda word: (len(by_token[word]), word))[:4]:
            shortlist.update(dict.fromkeys(by_token[token][:MAX_COMPARISONS]))
        ranked = []
        for identifier in list(shortlist)[:MAX_COMPARISONS]:
            other = tokens_by_key[identifier]
            score = len(tokens & other) / len(tokens | other)
            if score >= 0.67 and identifier not in direct:
                ranked.append((-score, identifier))
        output[job.key] = tuple((direct + [identifier for _, identifier in sorted(ranked)])[:MAX_HINTS])
    return output
