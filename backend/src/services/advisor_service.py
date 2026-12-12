"""Student advisor chat with Redis-held turns."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from hashlib import sha256

import grpc
from redis.asyncio import Redis

from services.grpc.advisor_client import AdvisorClient

log = logging.getLogger(__name__)

MAX_TURNS = 6  # last N turns passed to the advisor
TURNS_TTL = 2 * 3600

UNAVAILABLE = {
    "code": "advisor_unavailable",
    "message": "The advisor is not available right now. Please try again in a moment.",
    "retryable": True,
}


class ChatHistory:
    """Recent turns scoped to a user, session and the profile used for those turns."""

    def __init__(self, redis: Redis, profile: dict | None = None) -> None:
        self._redis = redis
        self._scope = sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest() if profile is not None else ""

    def key(self, user_id: str, session_id: str) -> str:
        return f"chat:{user_id}:{session_id}:{self._scope}" if self._scope else f"chat:{user_id}:{session_id}"

    async def get(self, user_id: str, session_id: str) -> list[dict]:
        try:
            raw = await self._redis.get(self.key(user_id, session_id))
            return json.loads(raw) if raw else []
        except Exception:  # noqa: BLE001 - chat still works without history
            return []

    async def add_exchange(self, user_id: str, session_id: str, question: str, answer: str) -> None:
        turns = await self.get(user_id, session_id)
        turns += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        try:
            await self._redis.set(
                self.key(user_id, session_id), json.dumps(turns[-MAX_TURNS:]), ex=TURNS_TTL
            )
        except Exception:  # noqa: BLE001
            log.warning("could not store chat turns")


def sse(event: str, data_json: str) -> str:
    """One SSE frame. Multi-line data is split per the SSE spec."""
    lines = "".join(f"data: {line}\n" for line in (data_json.splitlines() or [""]))
    return f"event: {event}\n{lines}\n"


async def relay(
    advisor: AdvisorClient,
    history: ChatHistory,
    *,
    user_id: str,
    session_id: str,
    question: str,
    profile: dict | None = None,
) -> AsyncIterator[str]:
    events = relay_events(
        advisor, history, user_id=user_id, session_id=session_id, question=question, profile=profile
    )
    async with aclosing(events):
        async for event, data in events:
            yield sse(event, data)


async def relay_events(
    advisor: AdvisorClient,
    history: ChatHistory,
    *,
    user_id: str,
    session_id: str,
    question: str,
    profile: dict | None = None,
) -> AsyncIterator[tuple[str, str]]:
    """Relays advisor events unchanged. Cancels the gRPC call if the browser goes away (the advisor
    then stops all work and spends no more quota)."""
    turns = await history.get(user_id, session_id)
    call = advisor.ask(user_id=user_id, session_id=session_id, question=question, turns=turns, profile=profile)
    answer: list[str] = []
    finished = failed = False
    try:
        async for event in call:
            if event.type == "token":
                answer.append(json.loads(event.data_json).get("text", ""))
            elif event.type == "reset":
                answer.clear()  # the advisor is rewriting: drop the text so far
            elif event.type == "done":
                finished = True
            elif event.type == "error":
                failed = True
            yield event.type, event.data_json
    except grpc.aio.AioRpcError as exc:
        log.warning("advisor stream failed: %s", exc.code().name)
        failed = True
        yield "error", json.dumps(UNAVAILABLE)
    finally:
        call.cancel()  # no-op when the call already finished
    if finished and not failed and answer:
        await history.add_exchange(user_id, session_id, question, "".join(answer))
