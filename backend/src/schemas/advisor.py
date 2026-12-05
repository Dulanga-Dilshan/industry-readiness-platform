from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")


class CompareCvIn(BaseModel):
    job_key: str = Field(min_length=1, max_length=512)
    cv_id: UUID | None = None
    cv_text: str | None = Field(default=None, min_length=1, max_length=24000)

    @field_validator("cv_text", mode="before")
    @classmethod
    def strip_cv(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def check_cv_source(self) -> Self:
        if (self.cv_id is None) == (self.cv_text is None):
            raise ValueError("provide a saved CV or paste CV text")
        return self


class CompareCvOut(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    missing: list[str]
    changes: list[str]
    suggestions: list[str]
    skill_coverage: bool = False
