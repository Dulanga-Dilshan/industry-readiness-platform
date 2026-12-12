import secrets
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from core.timeutil import utcnow
from models.base import Base
from models.types import UTCDateTime


def _uuid() -> str:
    return str(uuid.uuid4())


def _display_name() -> str:
    """Random, so it says nothing about the person (not derived from the email or the id)."""
    return f"member-{secrets.token_hex(4)}"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(40), default=_display_name)  # public, in Community
    role: Mapped[str] = mapped_column(String(20), default="student")  # student|admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    university: Mapped[str | None] = mapped_column(String(20), default=None)
    university_name: Mapped[str | None] = mapped_column(String(120), default=None)
    faculty: Mapped[str | None] = mapped_column(String(30), default=None)
    current_semester: Mapped[str | None] = mapped_column(String(10), default=None)  # "3.1"
    target_cluster: Mapped[str | None] = mapped_column(String(60), default=None)
    self_assessed_skills: Mapped[list] = mapped_column(JSON, default=list)
    goals: Mapped[list] = mapped_column(JSON, default=list)
    constraints: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
