"""Community topics and replies.

`reply_count` and `last_activity_at` are stored on the topic. Every change to a topic's replies
first locks the topic row (an UPDATE or SELECT ... FOR UPDATE) in the same transaction, so
simultaneous writes and removals cannot leave the two out of step.
"""

import uuid
from datetime import datetime

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.community import DELETED_AUTHOR
from core.exceptions import NotFoundError
from core.timeutil import utcnow
from models.community import CommunityReply, CommunityTopic
from models.user import User
from schemas.community import ReplyIn, ReplyOut, Sort, TopicIn, TopicOut
from services import audit_service

_author = func.coalesce(User.display_name, DELETED_AUTHOR)

_ORDER = {
    Sort.latest: (CommunityTopic.last_activity_at.desc(),),
    Sort.popular: (CommunityTopic.reply_count.desc(), CommunityTopic.last_activity_at.desc()),
    Sort.unanswered: (CommunityTopic.created_at.desc(),),
}


def _topic_missing() -> NotFoundError:
    return NotFoundError("unknown topic")


def _require_id(value: str, error: NotFoundError) -> str:
    """A badly formed id is a 404, and never reaches the database. Returns the stored spelling."""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise error from None


def _ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _topic_out(topic: CommunityTopic, author: str) -> TopicOut:
    return TopicOut(
        id=topic.id, title=topic.title, body=topic.body, category=topic.category, author=author,
        created_at=_ms(topic.created_at), last_activity_at=_ms(topic.last_activity_at),
        reply_count=topic.reply_count,
    )


def _reply_out(reply: CommunityReply, author: str) -> ReplyOut:
    return ReplyOut(
        id=reply.id, topic_id=reply.topic_id, author=author, body=reply.body,
        created_at=_ms(reply.created_at),
    )


def _with_author(model):
    return select(model, _author).outerjoin(User, User.id == model.author_id)


async def list_topics(
    session: AsyncSession, *, category: str | None, q: str | None, sort: Sort, limit: int, offset: int
) -> tuple[list[TopicOut], int]:
    conds = []
    if category:
        conds.append(CommunityTopic.category == category)
    if q:
        # autoescape: % and _ in the search text match literally
        conds.append(or_(
            CommunityTopic.title.icontains(q, autoescape=True),
            CommunityTopic.body.icontains(q, autoescape=True),
            _author.icontains(q, autoescape=True),
        ))
    if sort is Sort.unanswered:
        conds.append(CommunityTopic.reply_count == 0)

    count = (select(func.count()).select_from(CommunityTopic)
             .outerjoin(User, User.id == CommunityTopic.author_id).where(*conds))
    total = (await session.execute(count)).scalar_one()
    rows = await session.execute(
        _with_author(CommunityTopic).where(*conds)
        .order_by(*_ORDER[sort], CommunityTopic.id).limit(limit).offset(offset)
    )
    return [_topic_out(topic, author) for topic, author in rows], total


async def get_topic(session: AsyncSession, topic_id: str) -> tuple[TopicOut, list[ReplyOut]]:
    topic_id = _require_id(topic_id, _topic_missing())
    row = (await session.execute(
        _with_author(CommunityTopic).where(CommunityTopic.id == topic_id)
    )).first()
    if row is None:
        raise _topic_missing()
    replies = await session.execute(
        _with_author(CommunityReply).where(CommunityReply.topic_id == topic_id)
        .order_by(CommunityReply.created_at, CommunityReply.id)
    )
    return _topic_out(*row), [_reply_out(reply, author) for reply, author in replies]


async def create_topic(session: AsyncSession, user: User, data: TopicIn) -> TopicOut:
    now = utcnow()
    topic = CommunityTopic(
        author_id=user.id, category=data.category.value, title=data.title, body=data.body,
        reply_count=0, created_at=now, last_activity_at=now,
    )
    session.add(topic)
    await session.commit()
    return _topic_out(topic, user.display_name)


async def add_reply(session: AsyncSession, user: User, topic_id: str, data: ReplyIn) -> ReplyOut:
    topic_id = _require_id(topic_id, _topic_missing())
    now = utcnow()
    # The counter update comes first: it is atomic, and it locks the topic until commit.
    updated = await session.execute(
        update(CommunityTopic).where(CommunityTopic.id == topic_id).values(
            reply_count=CommunityTopic.reply_count + 1,
            # GREATEST(), written so that SQLite (tests) understands it too
            last_activity_at=case(
                (CommunityTopic.last_activity_at > now, CommunityTopic.last_activity_at),
                else_=now,
            ),
        ).execution_options(synchronize_session=False)
    )
    if updated.rowcount == 0:
        raise _topic_missing()
    reply = CommunityReply(topic_id=topic_id, author_id=user.id, body=data.body, created_at=now)
    session.add(reply)
    await session.commit()  # both changes, or neither
    return _reply_out(reply, user.display_name)


# --- moderation (admin only) ----------------------------------------------------------------
async def _lock_topic(session: AsyncSession, topic_id: str) -> CommunityTopic | None:
    return (await session.execute(
        select(CommunityTopic).where(CommunityTopic.id == topic_id).with_for_update()
    )).scalar_one_or_none()


async def remove_topic(session: AsyncSession, admin_id: str, topic_id: str) -> None:
    topic_id = _require_id(topic_id, _topic_missing())
    topic = await _lock_topic(session, topic_id)
    if topic is None:
        raise _topic_missing()
    # The audit row records who and what, not the text: removed abuse is not copied elsewhere.
    audit_service.record(
        session, user_id=admin_id, action="community.topic.delete", target=topic_id,
        before={"author_id": topic.author_id, "category": topic.category,
                "reply_count": topic.reply_count},
    )
    await session.execute(delete(CommunityReply).where(CommunityReply.topic_id == topic_id))
    await session.delete(topic)
    await session.commit()


async def remove_reply(session: AsyncSession, admin_id: str, reply_id: str) -> None:
    missing = NotFoundError("unknown reply")
    reply_id = _require_id(reply_id, missing)
    found = (await session.execute(
        select(CommunityReply.topic_id, CommunityReply.author_id)
        .where(CommunityReply.id == reply_id)
    )).first()
    if found is None:
        raise missing
    topic = await _lock_topic(session, found.topic_id)
    if topic is None:
        raise missing
    removed = await session.execute(delete(CommunityReply).where(CommunityReply.id == reply_id))
    if removed.rowcount == 0:  # another admin removed it while we waited for the lock
        raise missing
    latest = (await session.execute(
        select(CommunityReply.created_at).where(CommunityReply.topic_id == topic.id)
        .order_by(CommunityReply.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    topic.reply_count -= 1
    topic.last_activity_at = latest or topic.created_at
    audit_service.record(
        session, user_id=admin_id, action="community.reply.delete", target=reply_id,
        before={"author_id": found.author_id, "topic_id": found.topic_id},
    )
    await session.commit()
