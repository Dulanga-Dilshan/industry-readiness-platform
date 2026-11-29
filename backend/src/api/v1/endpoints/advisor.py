import uuid

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from api.deps import AdvisorDep, CurrentUser, DbDep, RedisDep
from core.config import get_settings
from core.ratelimit import hit
from schemas.advisor import AskIn
from services import advisor_service, user_service

router = APIRouter(prefix="/advisor", tags=["advisor"])


@router.post("/ask")
async def ask(body: AskIn, user: CurrentUser, db: DbDep, redis: RedisDep, advisor: AdvisorDep) -> StreamingResponse:
    """Streams the advisor's answer as server-sent events (status, corrected, rerouting, reset,
    token, source, tool, note, done, error). The frontend must discard text on `reset`.
    The student is always the authenticated user; the client cannot choose a user_id."""
    await hit(redis, f"ask:{user.id}", get_settings().advisor_asks_per_minute, 60)
    session_id = body.session_id or uuid.uuid4().hex
    await user_service.ensure_synced(advisor, redis, db, user.id)
    stream = advisor_service.relay(
        advisor, advisor_service.ChatHistory(redis),
        user_id=user.id, session_id=session_id, question=body.question,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Session-Id": session_id},
    )
