import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core import clusters

SEMESTER = re.compile(r"[1-4]\.[12]")
University = Literal["vavuniya", "other", "not_enrolled"]
Faculty = Literal["technological_studies", "applied_science", "business_studies"]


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


class AcademicProfile(BaseModel):
    university: University | None = None
    university_name: str | None = Field(default=None, max_length=120)
    faculty: Faculty | None = None
    current_semester: str | None = Field(default=None, examples=["3.1"])
    target_cluster: str | None = Field(default=None, examples=["Data & AI"])

    @field_validator("university_name", mode="before")
    @classmethod
    def _university_name(cls, v):
        return (" ".join(v.split()) or None) if isinstance(v, str) else v

    @field_validator("current_semester")
    @classmethod
    def _semester(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not SEMESTER.fullmatch(v):
            raise ValueError("Choose year 1 to 4 and semester 1 or 2.")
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

    @model_validator(mode="after")
    def _affiliation(self):
        if self.university == "vavuniya":
            if not self.faculty:
                raise ValueError("Choose your University of Vavuniya faculty.")
            if self.faculty == "technological_studies" and not self.current_semester:
                raise ValueError("Choose your current year and semester.")
        elif self.faculty:
            raise ValueError("Faculty selection is available for University of Vavuniya.")
        if self.university == "other" and not self.university_name:
            raise ValueError("Enter your university name.")
        if self.university != "other" and self.university_name:
            raise ValueError("Enter a university name only when selecting another university.")
        if self.university is not None and self.current_semester and self.faculty != "technological_studies":
            raise ValueError("Semester selection is available for Technological Studies at Vavuniya.")
        return self


class ProfileIn(AcademicProfile):
    self_assessed_skills: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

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

    university: University | None = None
    university_name: str | None = None
    faculty: Faculty | None = None
    current_semester: str | None = None
    target_cluster: str | None = None
    self_assessed_skills: list[str] = []
    goals: list[str] = []
    constraints: list[str] = []
