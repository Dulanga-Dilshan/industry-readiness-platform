from datetime import datetime

from pydantic import BaseModel


class ClusterDemandItem(BaseModel):
    cluster: str
    count: int
    share_pct: float


class ClusterDemand(BaseModel):
    as_of: datetime
    items: list[ClusterDemandItem]


class SkillItem(BaseModel):
    skill: str
    count: int


class TopSkills(BaseModel):
    as_of: datetime
    items: list[SkillItem]


class TrendPoint(BaseModel):
    period: str  # "2026-10"
    count: int


class DemandTrend(BaseModel):
    as_of: datetime
    series: list[TrendPoint]
