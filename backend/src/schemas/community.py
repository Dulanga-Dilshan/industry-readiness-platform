"""Community DTOs. JSON names are camelCase and timestamps are Unix milliseconds, because that
is what the frontend types expect (unlike the rest of this API)."""

from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from pydantic.alias_generators import to_camel

from core.community import CATEGORIES, REPLY_BODY_MAX, TITLE_MAX, TOPIC_BODY_MAX

Category = StrEnum("Category", {f"C{i}": name for i, name in enumerate(CATEGORIES)})


class Sort(StrEnum):
    latest = "latest"
    popular = "popular"
    unanswered = "unanswered"


def _storable(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("must be valid Unicode text") from exc
    return value


def _text(max_length: int):
    """Trimmed plain text. Inner line breaks are kept; nothing is HTML-encoded."""
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length),
        AfterValidator(_storable),
    ]


class TopicIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an `author` or `userId` field is a 422

    title: _text(TITLE_MAX)
    body: _text(TOPIC_BODY_MAX)
    category: Category


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: _text(REPLY_BODY_MAX)


class _CamelOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TopicOut(_CamelOut):
    id: str
    title: str
    body: str
    category: str
    author: str
    created_at: int
    last_activity_at: int
    reply_count: int


class ReplyOut(_CamelOut):
    id: str
    topic_id: str
    author: str
    body: str
    created_at: int


class TopicList(BaseModel):
    items: list[TopicOut]
    total: int


class TopicDetail(BaseModel):
    topic: TopicOut
    replies: list[ReplyOut]
