import logging
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, or_, select

from api.deps import AdminUser, AdvisorDep, DbDep, RedisDep, SettingsServiceDep
from core.exceptions import AppError
from models.audit import AuditLog
from models.community import CommunityTopic
from models.ingest import IngestRun
from models.job import Job
from schemas.admin import AuditOut, IngestRunOut, ModelUpdate, ProbeIn, SettingsUpdate
from services import audit_service, community_service, ingest_service
from services.settings_service import SPECS

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview")
async def overview(_: AdminUser, db: DbDep) -> dict:
    jobs = await db.scalar(select(func.count()).select_from(Job))
    categories = (await db.execute(
        select(CommunityTopic.category, func.count(), func.sum(CommunityTopic.reply_count))
        .group_by(CommunityTopic.category).order_by(CommunityTopic.category)
    )).all()
    return {
        "jobs": jobs,
        "community": [{"category": category, "topics": topics, "replies": replies}
                      for category, topics, replies in categories],
    }


# --- system settings ------------------------------------------------------------------------
@router.get("/settings")
async def get_settings_(_: AdminUser, settings: SettingsServiceDep) -> dict:
    specs = {
        k: {"type": s.type.__name__, "default": s.default, "min": s.min, "max": s.max, "description": s.description}
        for k, s in SPECS.items()
    }
    return {"settings": await settings.get_all(), "specs": specs}


@router.put("/settings")
async def put_settings(body: SettingsUpdate, admin: AdminUser, db: DbDep, settings: SettingsServiceDep) -> dict:
    before, after = await settings.set_many(db, body.settings, admin.id)
    if after:
        audit_service.record(db, user_id=admin.id, action="settings.update", target="app_settings",
                             before=before, after=after)
    await db.commit()
    await settings.invalidate()
    return {"settings": await settings.get_all()}


# --- ingest ---------------------------------------------------------------------------------
@router.get("/ingest/runs", response_model=list[IngestRunOut])
async def ingest_runs(_: AdminUser, db: DbDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    q = select(IngestRun).order_by(IngestRun.started_at.desc(), IngestRun.id.desc()).limit(limit)
    return (await db.execute(q)).scalars().all()


@router.post("/ingest/run", status_code=202)
async def trigger_ingest(admin: AdminUser, db: DbDep, redis: RedisDep) -> dict:
    """Run a scrape now (in the worker). One run at a time."""
    if await ingest_service.is_running(redis):
        raise AppError("a scrape is already running", code="ingest_running", status_code=409)
    from workers.tasks.ingest import run

    try:
        run.delay("admin")
    except Exception as exc:  # noqa: BLE001
        log.error("could not queue ingest: %s", exc)
        raise AppError("the job queue is not available", code="queue_unavailable", status_code=503) from exc
    audit_service.record(db, user_id=admin.id, action="ingest.trigger", target="ingest")
    await db.commit()
    return {"queued": True}


# --- advisor proxy (x-admin-key is added server-side, never sent to the browser) -------------
@router.get("/advisor/status")
async def advisor_status(_: AdminUser, advisor: AdvisorDep) -> dict:
    return await advisor.get_status()


@router.get("/advisor/model")
async def advisor_model(_: AdminUser, advisor: AdvisorDep) -> dict:
    return await advisor.get_model_config()


@router.put("/advisor/model")
async def set_advisor_model(body: ModelUpdate, admin: AdminUser, db: DbDep, advisor: AdvisorDep) -> dict:
    if not body.tier and not body.provider:
        raise AppError("give a tier (with order) and/or a provider", code="validation_error", status_code=422)
    if body.tier and not body.order:
        raise AppError("order is required when tier is set", code="validation_error", status_code=422)
    before = await advisor.get_model_config()
    after = await advisor.set_model(
        tier=body.tier, order=body.order, provider=body.provider,
        enabled=body.enabled, personal_data_ok=body.personal_data_ok,
    )
    audit_service.record(db, user_id=admin.id, action="advisor.set_model",
                         target=body.provider or body.tier, before=before, after=after)
    await db.commit()
    return after


@router.get("/advisor/providers")
async def advisor_providers(_: AdminUser, advisor: AdvisorDep) -> dict:
    return await advisor.list_providers()


@router.get("/advisor/usage")
async def advisor_usage(
    _: AdminUser, advisor: AdvisorDep, since_seconds: Annotated[int, Query(ge=0)] = 0
) -> dict:
    return await advisor.get_usage(since_seconds)


@router.post("/advisor/probe")
async def advisor_probe(body: ProbeIn, admin: AdminUser, db: DbDep, advisor: AdvisorDep) -> dict:
    result = await advisor.probe_providers(body.providers)
    audit_service.record(db, user_id=admin.id, action="advisor.probe", target=",".join(body.providers or []) or "all")
    await db.commit()
    return result


@router.post("/advisor/reindex")
async def advisor_reindex(admin: AdminUser, db: DbDep, advisor: AdvisorDep) -> dict:
    result = await advisor.reindex_knowledge()
    audit_service.record(db, user_id=admin.id, action="advisor.reindex", target="knowledge_base")
    await db.commit()
    return result


# --- community moderation -------------------------------------------------------------------
@router.delete("/community/topics/{topic_id}", status_code=204)
async def delete_community_topic(topic_id: str, admin: AdminUser, db: DbDep) -> Response:
    """Removes the topic and all its replies."""
    await community_service.remove_topic(db, admin.id, topic_id)
    return Response(status_code=204)


@router.delete("/community/replies/{reply_id}", status_code=204)
async def delete_community_reply(reply_id: str, admin: AdminUser, db: DbDep) -> Response:
    await community_service.remove_reply(db, admin.id, reply_id)
    return Response(status_code=204)


# --- audit ----------------------------------------------------------------------------------
@router.get("/audit", response_model=list[AuditOut])
async def audit(
    _: AdminUser,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str | None, Query(max_length=120)] = None,
    action_prefix: Annotated[str | None, Query(max_length=80)] = None,
):
    query = select(AuditLog)
    if q and (search := q.strip()):
        query = query.where(or_(AuditLog.action.icontains(search, autoescape=True),
                                AuditLog.target.icontains(search, autoescape=True),
                                AuditLog.user_id.icontains(search, autoescape=True)))
    if action_prefix:
        query = query.where(AuditLog.action.startswith(action_prefix, autoescape=True))
    query = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
    return (await db.execute(query)).scalars().all()
