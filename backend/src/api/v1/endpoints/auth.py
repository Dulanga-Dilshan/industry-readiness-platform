from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import OAuth2PasswordRequestForm

from api.deps import DbDep, RedisDep
from core.config import get_settings
from core.ratelimit import hit
from schemas.token import Credentials, RefreshIn, RegisterIn, TokenPair
from schemas.user import UserOut
from services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _login(request: Request, db: DbDep, redis: RedisDep, email: str, password: str) -> TokenPair:
    cfg = get_settings()
    await hit(redis, f"login:ip:{_ip(request)}", cfg.login_per_minute_ip, 60)
    await hit(redis, f"login:email:{auth_service.normalize_email(email)}", cfg.login_per_minute_email, 60)
    user = await auth_service.authenticate(db, email, password)
    return auth_service.issue_tokens(user)


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterIn, request: Request, db: DbDep, redis: RedisDep) -> UserOut:
    """Create a student account. (Not in the first plan draft: students need a way to sign up.)"""
    await hit(redis, f"register:ip:{_ip(request)}", get_settings().register_per_hour_ip, 3600)
    return await auth_service.register(db, body.email, body.password, academic=body)


@router.post("/login", response_model=TokenPair)
async def login(body: Credentials, request: Request, db: DbDep, redis: RedisDep) -> TokenPair:
    return await _login(request, db, redis, body.email, body.password)


@router.post("/token", response_model=TokenPair, include_in_schema=True)
async def token(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: DbDep, redis: RedisDep
) -> TokenPair:
    """Same as /login but form-encoded (username = email). This is what Swagger's Authorize button calls."""
    return await _login(request, db, redis, form.username, form.password)


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshIn, db: DbDep, redis: RedisDep) -> TokenPair:
    return await auth_service.refresh(db, redis, body.refresh_token)


@router.post("/logout", status_code=204)
async def logout(body: RefreshIn, redis: RedisDep) -> Response:
    """Revokes the refresh token. The short-lived access token stays valid until it expires."""
    await auth_service.logout(redis, body.refresh_token)
    return Response(status_code=204)
