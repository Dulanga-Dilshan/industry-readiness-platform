from datetime import datetime

from sqlalchemy import Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from core.timeutil import utcnow
from models.base import Base
from models.types import UTCDateTime


class Job(Base):
    __tablename__ = "jobs"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)  # "source:id" from the scraper
    source: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[str] = mapped_column(String(150))
    title: Mapped[str] = mapped_column(String(500), default="")
    company: Mapped[str] = mapped_column(String(300), default="")
    company_logo_url: Mapped[str] = mapped_column(Text, default="")  # "" = no logo found
    location: Mapped[str] = mapped_column(String(300), default="")
    link: Mapped[str] = mapped_column(String(1000), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime)
    cluster: Mapped[str] = mapped_column(String(40), default="other")  # slug
    confidence: Mapped[float] = mapped_column(Float, default=0.0)

    __table_args__ = (
        Index("ix_jobs_cluster", "cluster"),
        Index("ix_jobs_collected_at", "collected_at"),
    )


class JobSkill(Base):
    __tablename__ = "job_skills"

    job_key: Mapped[str] = mapped_column(
        ForeignKey("jobs.key", ondelete="CASCADE"), primary_key=True
    )
    skill: Mapped[str] = mapped_column(String(80), primary_key=True)

    __table_args__ = (Index("ix_job_skills_skill", "skill"),)


class SeenJobKey(Base):
    """Every key ever collected. NOT pruned with jobs, so the scraper does not return
    pruned jobs as new again (plan section 3.4)."""

    __tablename__ = "seen_job_keys"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
