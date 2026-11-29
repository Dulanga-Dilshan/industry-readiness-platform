from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from core.community import CATEGORIES, REPLY_BODY_MAX, TITLE_MAX, TOPIC_BODY_MAX
from core.timeutil import utcnow
from models.base import Base
from models.types import UTCDateTime
from models.user import _uuid

_CATEGORY_SQL = ", ".join(f"'{c}'" for c in CATEGORIES)


class CommunityTopic(Base):
    __tablename__ = "community_topics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    author_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    category: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    body: Mapped[str] = mapped_column(Text)
    reply_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_activity_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    # trim() with one argument only strips spaces; the API also rejects tab/newline-only text.
    __table_args__ = (
        CheckConstraint(f"category IN ({_CATEGORY_SQL})", name="category"),
        CheckConstraint("trim(title) <> ''", name="title_not_blank"),
        CheckConstraint(f"trim(body) <> '' AND length(body) <= {TOPIC_BODY_MAX}", name="body"),
        CheckConstraint("reply_count >= 0", name="reply_count"),
        Index("ix_community_topics_latest", text("last_activity_at DESC"), "id"),
        Index("ix_community_topics_category", "category", text("last_activity_at DESC"), "id"),
        Index("ix_community_topics_popular", text("reply_count DESC"), text("last_activity_at DESC"), "id"),
        Index(
            "ix_community_topics_unanswered", text("created_at DESC"), "id",
            postgresql_where=text("reply_count = 0"), sqlite_where=text("reply_count = 0"),
        ),
        Index("ix_community_topics_author_id", "author_id"),
    )


class CommunityReply(Base):
    __tablename__ = "community_replies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    topic_id: Mapped[str] = mapped_column(ForeignKey("community_topics.id", ondelete="CASCADE"))
    author_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint(f"trim(body) <> '' AND length(body) <= {REPLY_BODY_MAX}", name="body"),
        Index("ix_community_replies_topic", "topic_id", "created_at", "id"),
        Index("ix_community_replies_author_id", "author_id"),
    )
