from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from api.deps import CurrentUser, DbDep, RedisDep
from core.community import SEARCH_MAX
from core.config import get_settings
from core.exceptions import AppError
from core.net import client_ip
from core.ratelimit import hit
from schemas.community import (
    Category, ReplyIn, ReplyOut, Sort, TopicDetail, TopicIn, TopicList, TopicOut,
)
from services import community_service

router = APIRouter(prefix="/community", tags=["community"])


async def _limit_reads(request: Request, redis: RedisDep) -> None:
    cfg = get_settings()
    await hit(redis, f"community:read:{client_ip(request)}", cfg.community_reads_per_minute_ip, 60)


# The GET routes are public: they take no token, and ignore one if it is sent.
@router.get("/topics", response_model=TopicList, dependencies=[Depends(_limit_reads)])
async def list_topics(
    request: Request,
    db: DbDep,
    redis: RedisDep,
    category: str | None = None,
    q: str | None = None,
    sort: Sort = Sort.latest,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,  # "Load more" grows the limit: 10, 20, 30...
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> TopicList:
    if category and category not in [c.value for c in Category]:
        raise AppError("category: unknown category", code="validation_error", status_code=422)
    q = (q or "").strip()
    if len(q) > SEARCH_MAX or "\x00" in q:
        raise AppError(f"q: must be plain text of at most {SEARCH_MAX} characters",
                       code="validation_error", status_code=422)
    if q:
        await hit(redis, f"community:search:{client_ip(request)}",
                  get_settings().community_searches_per_minute_ip, 60)
    items, total = await community_service.list_topics(
        db, category=category or None, q=q or None, sort=sort, limit=limit, offset=offset
    )
    return TopicList(items=items, total=total)


@router.get("/topics/{topic_id}", response_model=TopicDetail, dependencies=[Depends(_limit_reads)])
async def get_topic(topic_id: str, db: DbDep) -> TopicDetail:
    topic, replies = await community_service.get_topic(db, topic_id)
    return TopicDetail(topic=topic, replies=replies)


# Students and admins may post. The author is always the logged-in user.
@router.post("/topics", response_model=TopicOut, status_code=201)
async def create_topic(body: TopicIn, user: CurrentUser, db: DbDep, redis: RedisDep) -> TopicOut:
    await hit(redis, f"community:topic:{user.id}", get_settings().community_topics_per_hour, 3600)
    return await community_service.create_topic(db, user, body)


@router.post("/topics/{topic_id}/replies", response_model=ReplyOut, status_code=201)
async def add_reply(
    topic_id: str, body: ReplyIn, user: CurrentUser, db: DbDep, redis: RedisDep
) -> ReplyOut:
    await hit(redis, f"community:reply:{user.id}", get_settings().community_replies_per_5_minutes, 300)
    return await community_service.add_reply(db, user, topic_id, body)
