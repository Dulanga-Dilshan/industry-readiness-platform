import logging

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.config import get_settings
from core.exceptions import AppError, UnauthorizedError
from core.security import create_token, decode_token, hash_password, verify_password
from core.timeutil import utcnow
from models.user import User, UserProfile
from schemas.token import TokenPair
from schemas.user import AcademicProfile

log = logging.getLogger(__name__)
DENY_PREFIX = "deny:refresh:"


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def register(session: AsyncSession, email: str, password: str, role: str = "student",
                   *, academic: AcademicProfile | None = None) -> User:
    email = normalize_email(email)
    exists = (await session.execute(select(User.id).where(User.email == email))).first()
    if exists:
        raise AppError("an account with this email already exists", code="email_taken", status_code=409)
    user = User(email=email, password_hash=hash_password(password), role=role)
    session.add(user)
    if academic is not None and (academic.university or academic.target_cluster or academic.current_semester):
        await session.flush()
        session.add(UserProfile(user_id=user.id, university=academic.university,
                                university_name=academic.university_name, faculty=academic.faculty,
                                current_semester=academic.current_semester, target_cluster=academic.target_cluster))
    await session.commit()
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = (await session.execute(select(User).where(User.email == normalize_email(email)))).scalar_one_or_none()
    ok = verify_password(password, user.password_hash if user else None)
    if not user or not ok or not user.is_active:
        # one message for every failure: do not reveal which emails exist
        raise UnauthorizedError("incorrect email or password", code="invalid_credentials")
    return user


def issue_tokens(user: User) -> TokenPair:
    access, _, _ = create_token(user.id, user.role, "access")
    refresh, _, _ = create_token(user.id, user.role, "refresh")
    return TokenPair(
        access_token=access, refresh_token=refresh, expires_in=get_settings().access_token_minutes * 60
    )


async def _deny(redis: Redis, jti: str, exp: int) -> None:
    ttl = max(exp - int(utcnow().timestamp()), 1)
    await redis.set(DENY_PREFIX + jti, "1", ex=ttl)


async def refresh(session: AsyncSession, redis: Redis, refresh_token: str) -> TokenPair:
    """Rotation: the presented refresh token is used up, a new pair is issued."""
    payload = decode_token(refresh_token, "refresh")
    if await redis.exists(DENY_PREFIX + payload["jti"]):
        raise UnauthorizedError("refresh token already used or revoked", code="invalid_token")
    user = await session.get(User, payload["sub"])
    if not user or not user.is_active:
        raise UnauthorizedError("invalid or expired token", code="invalid_token")
    await _deny(redis, payload["jti"], payload["exp"])
    return issue_tokens(user)


async def logout(redis: Redis, refresh_token: str) -> None:
    try:
        payload = decode_token(refresh_token, "refresh")
    except UnauthorizedError:
        return  # already invalid: nothing to revoke
    await _deny(redis, payload["jti"], payload["exp"])


async def seed_admin(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Create the admin from ADMIN_EMAIL / ADMIN_PASSWORD if missing. Never overwrites an
    existing account (changing the env password later does not reset it)."""
    cfg = get_settings()
    async with session_factory() as session:
        existing = (await session.execute(
            select(User).where(User.email == normalize_email(cfg.admin_email))
        )).scalar_one_or_none()
        if existing:
            return
        await register(session, cfg.admin_email, cfg.admin_password, role="admin")
        log.info("seeded admin account %s", cfg.admin_email)


