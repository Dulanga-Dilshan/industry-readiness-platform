from datetime import datetime

from pydantic import BaseModel


class JobOut(BaseModel):
    key: str
    title: str
    company: str
    company_logo_url: str | None = None
    cluster: str | None = None
    skills: list[str] = []
    location: str | None = None
    posted_at: datetime | None = None
    collected_at: datetime | None = None
    link: str
    description: str | None = None  # only on GET /jobs/{key}


class JobList(BaseModel):
    as_of: datetime | None = None
    total: int
    items: list[JobOut]


class JobDetail(BaseModel):
    job: JobOut
