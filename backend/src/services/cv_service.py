import logging
from collections.abc import Callable
from functools import lru_cache
from io import BytesIO
from uuid import uuid4

from minio import Minio
from minio.error import MinioException, S3Error
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from urllib3 import PoolManager, Timeout
from urllib3.exceptions import HTTPError

from core.config import get_settings
from core.exceptions import AppError, NotFoundError, UnauthorizedError
from models.cv import UserCV
from models.user import User

MAX_CVS = 3
MAX_CV_BYTES = 5 * 1024 * 1024
PDF_TYPE = "application/pdf"
log = logging.getLogger(__name__)


@lru_cache
def _storage() -> Minio:
    settings = get_settings()
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
        region="us-east-1",
        http_client=PoolManager(timeout=Timeout(connect=3, read=15), retries=False),
    )


def _put_object(object_name: str, data: bytes) -> None:
    client = _storage()
    bucket = get_settings().minio_bucket
    if not client.bucket_exists(bucket):
        try:
            client.make_bucket(bucket)
        except S3Error as exc:
            if exc.code != "BucketAlreadyOwnedByYou":
                raise
    client.put_object(bucket, object_name, BytesIO(data), len(data), content_type=PDF_TYPE)


def _get_object(object_name: str) -> bytes:
    response = _storage().get_object(get_settings().minio_bucket, object_name)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def _remove_object(object_name: str) -> None:
    try:
        _storage().remove_object(get_settings().minio_bucket, object_name)
    except S3Error as exc:
        if exc.code not in {"NoSuchKey", "NoSuchBucket"}:
            raise


async def _storage_call[T](operation: Callable[..., T], *args: object) -> T:
    try:
        return await run_in_threadpool(operation, *args)
    except (MinioException, HTTPError, OSError) as exc:
        if operation is _get_object and isinstance(exc, S3Error) and exc.code in {
            "NoSuchKey", "NoSuchBucket"
        }:
            raise NotFoundError("CV file not found") from exc
        log.warning("CV storage operation %s failed (%s)", operation.__name__, type(exc).__name__)
        raise AppError("CV storage is temporarily unavailable", code="cv_storage_unavailable", status_code=503) from exc


async def lock_owner(session: AsyncSession, user_id: str) -> None:
    # Serialize upload, deletion and account cleanup for this owner in PostgreSQL.
    owner = await session.scalar(select(User.id).where(User.id == user_id, User.is_active).with_for_update())
    if owner is None:
        raise UnauthorizedError("account not available", code="invalid_token")


async def list_cvs(session: AsyncSession, user_id: str) -> list[UserCV]:
    query = select(UserCV).where(UserCV.user_id == user_id).order_by(UserCV.created_at.desc(), UserCV.id)
    return list(await session.scalars(query))


async def _owned_cv(session: AsyncSession, user_id: str, cv_id: str) -> UserCV:
    cv = await session.scalar(select(UserCV).where(UserCV.id == cv_id, UserCV.user_id == user_id))
    if cv is None:
        raise NotFoundError("CV not found")
    return cv


async def upload(session: AsyncSession, user_id: str, filename: str, data: bytes) -> UserCV:
    await lock_owner(session, user_id)
    if len(await list_cvs(session, user_id)) >= MAX_CVS:
        raise AppError("Delete a saved CV before uploading another", code="cv_limit_reached", status_code=409)

    cv = UserCV(id=str(uuid4()), user_id=user_id, filename=filename, size_bytes=len(data))
    session.add(cv)
    await session.flush()
    object_name = cv.object_name
    try:
        await _storage_call(_put_object, object_name, data)
        await session.commit()
    except Exception:
        try:
            await _storage_call(_remove_object, object_name)
        except AppError:
            log.error("Could not clean up CV object %s after failed upload", object_name)
        raise
    return cv


async def download(session: AsyncSession, user_id: str, cv_id: str) -> tuple[UserCV, bytes]:
    cv = await _owned_cv(session, user_id, cv_id)
    return cv, await _storage_call(_get_object, cv.object_name)


def _extract_text(contents: bytes) -> str:
    try:
        pdf = PdfReader(BytesIO(contents))
        if pdf.is_encrypted:
            raise ValueError("encrypted PDF")
        pages = []
        remaining = 24000
        for page in pdf.pages[:20]:
            text = (page.extract_text() or "").strip()[:remaining]
            pages.append(text)
            remaining -= len(text) + 1
            if remaining <= 0:
                break
        text = "\n".join(pages).strip()
    except Exception as exc:
        raise AppError("Could not read this PDF. Paste your CV text instead.",
                       code="unreadable_cv", status_code=422) from exc
    if not text:
        raise AppError("This PDF has no selectable text. Paste your CV text instead.",
                       code="unreadable_cv", status_code=422)
    return text


async def comparison_text(session: AsyncSession, user_id: str, cv_id: str) -> str:
    _, contents = await download(session, user_id, cv_id)
    return await run_in_threadpool(_extract_text, contents)


async def delete(session: AsyncSession, user_id: str, cv_id: str) -> None:
    await lock_owner(session, user_id)
    cv = await _owned_cv(session, user_id, cv_id)
    await _storage_call(_remove_object, cv.object_name)
    await session.delete(cv)
    await session.commit()


async def remove_account_cvs(session: AsyncSession, user_id: str) -> None:
    await lock_owner(session, user_id)
    for cv in await list_cvs(session, user_id):
        await _storage_call(_remove_object, cv.object_name)
        await session.delete(cv)
    await session.flush()
