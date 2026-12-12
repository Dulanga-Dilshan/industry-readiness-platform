"""Typed settings. All values come from environment variables (or a local .env)."""

from functools import lru_cache
from ipaddress import ip_network
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEV_SECRETS = {
    "dev-service-secret", "dev-admin-key", "dev-jwt-secret-change-me-0123456789",
    "change-me", "readiness-minio-dev-password",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"  # dev | test | production

    # Storage
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/readiness"
    redis_url: str = "redis://localhost:6379/0"  # DB 0: cache + settings + rate limits
    celery_broker_url: str = "redis://localhost:6379/1"  # DB 1: Celery broker
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "readiness"
    minio_secret_key: str = "readiness-minio-dev-password"
    minio_bucket: str = "readiness-cvs"
    minio_secure: bool = False

    # ML services (gRPC, host:port)
    scraper_url: str = "localhost:50051"
    advisor_url: str = "localhost:50052"
    market_grpc_bind: str = "127.0.0.1:50053"
    scraper_job_index_enabled: bool = False
    scraper_job_index_secret: str = ""
    advisor_service_secret: str = "dev-service-secret"  # also checked on incoming tool calls
    advisor_admin_key: str = "dev-admin-key"  # admin proxy only, never sent to browsers

    # Auth (used from milestone 4)
    jwt_secret: str = "dev-jwt-secret-change-me-0123456789"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    admin_email: str = "admin@example.com"
    admin_password: str = "change-me"

    # HTTP
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )

    # Community rate limits
    community_topics_per_hour: int = 5  # per user
    community_replies_per_5_minutes: int = 10  # per user
    community_reads_per_minute_ip: int = 300
    community_searches_per_minute_ip: int = 120

    # Proxies (IP or CIDR, comma separated) whose X-Forwarded-For is believed. Empty = none.
    trusted_proxies: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Program (one for now; must match program.id in the advisor's curriculum.yaml)
    program_id: str = "EXAMPLE-PROGRAM"

    # Rate limits (per minute, Redis fixed window)
    advisor_asks_per_minute: int = 10
    login_per_minute_ip: int = 20
    login_per_minute_email: int = 10
    register_per_hour_ip: int = 10

    # Scraper
    scrape_timeout_seconds: float = 900.0

    # Health
    health_cache_seconds: int = 10
    health_timeout_seconds: float = 2.0

    @model_validator(mode="before")
    @classmethod
    def _split_origins(cls, data: dict) -> dict:
        if not isinstance(data, dict):
            return data
        for name in ("cors_origins", "trusted_proxies"):
            value = data.get(name)
            if isinstance(value, str):
                data[name] = [o.strip() for o in value.split(",") if o.strip()]
        return data

    @field_validator("trusted_proxies")
    @classmethod
    def _valid_proxies(cls, value: list[str]) -> list[str]:
        for item in value:
            ip_network(item, strict=False)  # fail at startup, not on the first request
        return value

    @model_validator(mode="after")
    def _no_dev_secrets_in_production(self) -> "Settings":
        if self.env == "production":
            bad = [
                name
                for name in (
                    "advisor_service_secret",
                    "advisor_admin_key",
                    "jwt_secret",
                    "admin_password",
                    "minio_secret_key",
                )
                if getattr(self, name) in _DEV_SECRETS
            ]
            if bad:
                raise ValueError(f"default secrets not allowed in production: {', '.join(bad)}")
            if len(self.jwt_secret) < 32:
                raise ValueError("jwt_secret must be at least 32 characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
