from datetime import datetime
from typing import Annotated
from urllib.parse import quote, unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel

from api.deps import CurrentUser, DbDep
from core.exceptions import AppError, ForbiddenError
from models.cv import UserCV
from models.user import User
from services import cv_service

router = APIRouter(prefix="/me/cvs", tags=["CVs"])


async def require_student(user: CurrentUser) -> User:
    if user.role != "student":
        raise ForbiddenError("CV uploads are available to students only")
    return user


CVUser = Annotated[User, Depends(require_student)]


class CVOut(BaseModel):
    id: str
    filename: str
    size_bytes: int
    created_at: datetime
    download_url: str


class CVList(BaseModel):
    items: list[CVOut]
    upload_url: str
    max_files: int
    max_file_bytes: int


def _cv_out(request: Request, cv: UserCV) -> CVOut:
    return CVOut(
        id=cv.id, filename=cv.filename, size_bytes=cv.size_bytes, created_at=cv.created_at,
        download_url=request.url_for("download_cv", cv_id=cv.id).path,
    )


@router.get("", response_model=CVList)
async def list_cvs(request: Request, response: Response, user: CVUser, db: DbDep) -> CVList:
    response.headers["Cache-Control"] = "private, no-store"
    return CVList(
        items=[_cv_out(request, cv) for cv in await cv_service.list_cvs(db, user.id)],
        upload_url=request.url_for("upload_cv").path,
        max_files=cv_service.MAX_CVS,
        max_file_bytes=cv_service.MAX_CV_BYTES,
    )


@router.post(
    "", status_code=201, response_model=CVOut,
    openapi_extra={"requestBody": {"required": True, "content": {
        cv_service.PDF_TYPE: {"schema": {"type": "string", "format": "binary"}},
    }}},
)
async def upload_cv(
    request: Request, response: Response, user: CVUser, db: DbDep,
    x_cv_filename: Annotated[str, Header(min_length=1, max_length=3060, description="URL-encoded filename")],
) -> CVOut:
    try:
        filename = unquote(x_cv_filename, errors="strict").replace("\\", "/").rsplit("/", 1)[-1].strip()
    except UnicodeDecodeError as exc:
        raise AppError("The filename contains invalid characters", code="invalid_cv") from exc
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != cv_service.PDF_TYPE or not filename.lower().endswith(".pdf") or len(filename) <= 4:
        raise AppError("Upload a PDF file", code="invalid_cv", status_code=415)
    if len(filename) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in filename):
        raise AppError("The filename contains invalid characters", code="invalid_cv")

    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > cv_service.MAX_CV_BYTES:
            raise AppError("CVs must be 5 MB or smaller", code="cv_too_large", status_code=413)
        data.extend(chunk)
    if not data.startswith(b"%PDF-") or len(data) <= 5:
        raise AppError("Upload a valid PDF file", code="invalid_cv", status_code=415)

    response.headers["Cache-Control"] = "private, no-store"
    return _cv_out(request, await cv_service.upload(db, user.id, filename, bytes(data)))


@router.get("/{cv_id}/download", response_class=Response, responses={200: {"content": {
    cv_service.PDF_TYPE: {"schema": {"type": "string", "format": "binary"}},
}}})
async def download_cv(cv_id: UUID, user: CVUser, db: DbDep) -> Response:
    cv, contents = await cv_service.download(db, user.id, str(cv_id))
    return Response(contents, media_type=cv_service.PDF_TYPE, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(cv.filename, safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/{cv_id}", status_code=204)
async def delete_cv(cv_id: UUID, user: CVUser, db: DbDep) -> Response:
    await cv_service.delete(db, user.id, str(cv_id))
    return Response(status_code=204)
