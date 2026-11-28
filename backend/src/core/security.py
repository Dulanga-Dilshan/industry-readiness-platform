"""Passwords (argon2), JWTs and constant-time secret comparison."""

import hmac
import uuid
from datetime import datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from core.config import get_settings
from core.exceptions import UnauthorizedError
from core.timeutil import utcnow

_hasher = PasswordHasher()
# Verified against when the email is unknown, so "no such user" costs the same time as "wrong password".
_DUMMY_HASH = _hasher.hash("not-a-real-password")

TokenType = Literal["access", "refresh"]


def secrets_match(provided: str | None, expected: str) -> bool:
    """Constant-time secret comparison (same idea as ml_common/auth.py)."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode(), expected.encode())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: str, role: str, kind: TokenType, now: datetime | None = None) -> tuple[str, str, datetime]:
    """Returns (token, jti, expires_at)."""
    cfg = get_settings()
    now = now or utcnow()
    life = timedelta(minutes=cfg.access_token_minutes) if kind == "access" else timedelta(days=cfg.refresh_token_days)
    jti = uuid.uuid4().hex
    exp = now + life
    payload = {"sub": user_id, "role": role, "type": kind, "jti": jti, "iat": now, "exp": exp}
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm), jti, exp


def decode_token(token: str, kind: TokenType) -> dict:
    cfg = get_settings()
    try:
        payload = jwt.decode(
            token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm], options={"require": ["exp", "sub", "jti"]}
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("invalid or expired token", code="invalid_token") from exc
    if payload.get("type") != kind:
        raise UnauthorizedError("wrong token type", code="invalid_token")
    return payload
