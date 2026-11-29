from datetime import date

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DailyClusterCount(Base):
    """Written at ingest time; survives job deletion so trends keep their history."""

    __tablename__ = "daily_cluster_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    cluster: Mapped[str] = mapped_column(String(40), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class DailySkillCount(Base):
    __tablename__ = "daily_skill_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    cluster: Mapped[str] = mapped_column(String(40), primary_key=True)
    skill: Mapped[str] = mapped_column(String(80), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
