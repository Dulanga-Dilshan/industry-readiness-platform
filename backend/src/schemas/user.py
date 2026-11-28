import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core import clusters

SEMESTER = re.compile(r"^\d\.\d$")  # same pattern as the advisor's curriculum validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    role: str
    created_at: datetime


def _clean_list(values: list[str], max_items: int, max_len: int, label: str) -> list[str]:
    out: list[str] = []
    for v in values:
        v = " ".join(v.split())
        if not v:
            continue
        if len(v) > max_len:
            raise ValueError(f"each {label} must be at most {max_len} characters")
        if v.lower() not in {o.lower() for o in out}:
            out.append(v)
    if len(out) > max_items:
        raise ValueError(f"at most {max_items} {label}s")
    return out


class ProfileIn(BaseModel):
    current_semester: str | None = Field(default=None, examples=["3.1"])
    target_cluster: str | None = Field(default=None, examples=["Data & AI"])
    self_assessed_skills: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

    @field_validator("current_semester")
    @classmethod
    def _semester(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not SEMESTER.match(v):
            raise ValueError("current_semester must look like 3.1 (year.semester)")
        return v

    @field_validator("target_cluster")
    @classmethod
    def _cluster(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        slug = clusters.to_slug(v)
        if slug is None:
            raise ValueError(f"target_cluster must be one of: {', '.join(clusters.NAMES)}")
        return clusters.to_name(slug)

    @field_validator("self_assessed_skills")
    @classmethod
    def _skills(cls, v: list[str]) -> list[str]:
        return _clean_list(v, 50, 60, "skill")

    @field_validator("goals", "constraints")
    @classmethod
    def _texts(cls, v: list[str]) -> list[str]:
        return _clean_list(v, 10, 200, "item")


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    current_semester: str | None = None
    target_cluster: str | None = None
    self_assessed_skills: list[str] = []
    goals: list[str] = []
    constraints: list[str] = []
