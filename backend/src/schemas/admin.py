from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SettingsUpdate(BaseModel):
    settings: dict[str, object] = Field(min_length=1)


class IngestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    finished_at: datetime | None
    status: str
    triggered_by: str
    total: int
    new_jobs: int
    per_source_counts: dict
    errors: dict


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str | None
    action: str
    target: str | None
    before: object | None
    after: object | None
    created_at: datetime


class ModelUpdate(BaseModel):
    """Set the provider order of a tier and/or enable/disable one provider."""

    tier: str | None = None
    order: list[str] | None = None
    provider: str | None = None
    enabled: bool | None = None
    personal_data_ok: bool | None = None


class ProbeIn(BaseModel):
    providers: list[str] | None = None
