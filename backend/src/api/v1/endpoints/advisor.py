import asyncio
import json
import uuid
from contextlib import aclosing

from fastapi import APIRouter, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from api.deps import AdvisorDep, CurrentUser, DbDep, RedisDep, current_user
from core.config import get_settings
from core.exceptions import AppError, NotFoundError
from core.ratelimit import hit
from schemas.advisor import AskIn, CompareCvIn, CompareCvOut
from services import advisor_service, cv_service, job_service, user_service

router = APIRouter(prefix="/advisor", tags=["advisor"])


@router.post("/ask")
async def ask(body: AskIn, user: CurrentUser, db: DbDep, redis: RedisDep, advisor: AdvisorDep) -> StreamingResponse:
    """Streams the advisor's answer as server-sent events (status, corrected, rerouting, reset,
    token, source, tool, note, done, error). The frontend must discard text on `reset`.
    The student is always the authenticated user; the client cannot choose a user_id."""
    await hit(redis, f"ask:{user.id}", get_settings().advisor_asks_per_minute, 60)
    session_id = body.session_id or uuid.uuid4().hex
    profile = await user_service.get_profile(db, user.id)
    await user_service.ensure_synced(advisor, redis, user.id, profile)
    context = user_service.advisor_profile(profile)
    stream = advisor_service.relay(
        advisor, advisor_service.ChatHistory(redis, context),
        user_id=user.id, session_id=session_id, question=body.question, profile=context,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Session-Id": session_id},
    )


@router.post("/compare-cv", response_model_exclude_defaults=True)
async def compare_cv(body: CompareCvIn, response: Response, user: CurrentUser, db: DbDep,
                     redis: RedisDep, advisor: AdvisorDep) -> CompareCvOut:
    await hit(redis, f"compare_cv:{user.id}", get_settings().advisor_asks_per_minute, 60)
    job = await job_service.get(db, body.job_key)
    if job is None:
        raise NotFoundError("unknown job", code="job_not_found")
    description = (job.description or "").strip()
    if not description:
        raise AppError("This job has no description to compare against.", code="missing_job_description", status_code=422)

    profile = await user_service.get_profile(db, user.id)
    career_context = None
    if profile:
        career_context = {
            "target_cluster": profile.target_cluster or "",
            "goals": profile.goals,
            "self_assessed_skills": profile.self_assessed_skills,
            "constraints": profile.constraints,
        }
    cv_text = body.cv_text if body.cv_id is None else await cv_service.comparison_text(db, user.id, str(body.cv_id))
    await db.rollback()  # release the read transaction before waiting for the model
    result = await advisor.compare_cv(job_description=description[:16000], cv_text=cv_text,
                                      job_title=job.title, job_skills=job.skills, profile=career_context)
    response.headers["Cache-Control"] = "private, no-store"
    return CompareCvOut.model_validate(result)


@router.websocket("/chat")
async def chat(websocket: WebSocket) -> None:
    settings = get_settings()
    origin = websocket.headers.get("origin")
    allowed = {f"{scheme}://{websocket.headers.get('host')}" for scheme in ("http", "https")}
    if origin and origin not in allowed and origin not in settings.cors_origins:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    state = websocket.app.state

    async def answer(raw: str) -> None:
        if len(raw) > 20000:
            raise ValueError("message too large")
        message = json.loads(raw)
        if not isinstance(message, dict):
            raise ValueError("invalid message")
        token = message.get("token")
        async with state.session_factory() as db:
            user = await current_user(token if isinstance(token, str) else None, db)
            body = AskIn.model_validate(message)
            user_id = user.id
            await hit(state.redis, f"ask:{user_id}", settings.advisor_asks_per_minute, 60)
            profile = await user_service.get_profile(db, user_id)
            await user_service.ensure_synced(state.advisor, state.redis, user_id, profile)
            context = user_service.advisor_profile(profile)

        session_id = body.session_id or uuid.uuid4().hex
        await websocket.send_json({"event": "session", "data": {"id": session_id}})
        events = advisor_service.relay_events(
            state.advisor, advisor_service.ChatHistory(state.redis, context),
            user_id=user_id, session_id=session_id, question=body.question, profile=context,
        )
        async with aclosing(events):
            async for event, data in events:
                await websocket.send_json({"event": event, "data": json.loads(data)})

    try:
        first = await asyncio.wait_for(websocket.receive(), timeout=10)
        if first["type"] == "websocket.disconnect":
            return
        raw = first.get("text")
        if raw is None:
            raise ValueError("text frame required")
        response_task = asyncio.create_task(answer(raw))
        receive_task = asyncio.create_task(websocket.receive())
        try:
            finished, _ = await asyncio.wait({response_task, receive_task}, return_when=asyncio.FIRST_COMPLETED)
            if receive_task in finished:
                message = receive_task.result()
                if message["type"] != "websocket.disconnect":
                    await websocket.close(code=1008)
                return
            await response_task
        finally:
            for task in (response_task, receive_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(response_task, receive_task, return_exceptions=True)
        await websocket.close()
    except WebSocketDisconnect:
        pass
    except (ValidationError, ValueError, TimeoutError, AppError) as exc:
        error = {"status": 422, "code": "validation_error", "message": "Send a valid question."}
        if isinstance(exc, AppError):
            error = {"status": exc.status_code, "code": exc.code, "message": exc.message,
                     "retry_after": int((exc.headers or {}).get("Retry-After", "0"))}
        try:
            await websocket.send_json({"event": "request_error", "data": error})
            await websocket.close()
        except WebSocketDisconnect:
            pass
