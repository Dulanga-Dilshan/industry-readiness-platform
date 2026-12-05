from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import OAuth2PasswordBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.exceptions import ForbiddenError, UnauthorizedError
from core.security import decode_token, secrets_match
from models.user import User
from services.grpc.advisor_client import AdvisorClient
from services.grpc.scraper_client import ScraperClient
from services.health_service import HealthService
from services.settings_service import SettingsService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


def get_health_service(request: Request) -> HealthService:
    return request.app.state.health_service


def get_settings_service(request: Request) -> SettingsService:
    return request.app.state.settings_service


def get_advisor(request: Request) -> AdvisorClient:
    return request.app.state.advisor


def get_scraper(request: Request) -> ScraperClient:
    return request.app.state.scraper


RedisDep = Annotated[Redis, Depends(get_redis)]
DbDep = Annotated[AsyncSession, Depends(get_db)]
HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]
SettingsServiceDep = Annotated[SettingsService, Depends(get_settings_service)]
AdvisorDep = Annotated[AdvisorClient, Depends(get_advisor)]
ScraperDep = Annotated[ScraperClient, Depends(get_scraper)]


async def current_user(token: Annotated[str | None, Depends(oauth2_scheme)], db: DbDep) -> User:
    if not token:
        raise UnauthorizedError("not authenticated", code="not_authenticated")
    payload = decode_token(token, "access")
    user = await db.get(User, payload["sub"])
    # Checked against the database on every request, so deactivating or deleting an account
    # takes effect immediately instead of when the token expires.
    if user is None or not user.is_active:
        raise UnauthorizedError("account not available", code="invalid_token")
    return user


async def require_admin(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        raise ForbiddenError("admin only")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(require_admin)]


@dataclass
class Principal:
    kind: str  # "guest" | "user" | "service"
    user_id: str | None = None


async def student_or_service(
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: DbDep,
    x_service_secret: Annotated[str | None, Header()] = None,
    x_user_id: Annotated[str | None, Header()] = None,
) -> Principal:
    """Public analytics and jobs reads, with validation for supplied credentials.
    A present-but-wrong secret is a 401 (it never falls back to the bearer token). The secret is
    only ever accepted here: user and admin routes use `current_user` / `require_admin`."""
    if x_service_secret is not None:
        if not secrets_match(x_service_secret, get_settings().advisor_service_secret):
            raise UnauthorizedError("invalid service secret", code="invalid_service_secret")
        return Principal("service", x_user_id)  # X-User-Id is informational only
    if token is None:
        return Principal("guest")
    user = await current_user(token, db)
    return Principal("user", user.id)


Reader = Annotated[Principal, Depends(student_or_service)]
