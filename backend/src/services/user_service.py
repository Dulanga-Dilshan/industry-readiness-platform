import logging

from redis.asyncio import Redis
from pydantic import ValidationError
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions import AppError
from models.community import CommunityReply, CommunityTopic
from models.user import User, UserProfile
from schemas.user import ProfileIn
from services.cv_service import remove_account_cvs
from services.grpc.advisor_client import AdvisorClient, AdvisorUnavailable

log = logging.getLogger(__name__)
SYNC_PREFIX = "advisor:synced:"
SYNC_TTL = 3600  # re-push hourly: the advisor treats its copy as a cache and may have restarted
VAVUNIYA_PROGRAM = "UOV-BICT-HONS"
VAVUNIYA_CURRICULUM_VERSION = "2020/2021"
AFFILIATION_FIELDS = ("university", "university_name", "faculty")


def advisor_profile(profile: UserProfile | None) -> dict:
    eligible = profile is not None and profile.university == "vavuniya" and profile.faculty == "technological_studies"
    return {
        "program_id": VAVUNIYA_PROGRAM if eligible else "",
        "institution_id": "vavuniya" if profile and profile.university == "vavuniya" else "",
        "curriculum_version": VAVUNIYA_CURRICULUM_VERSION if eligible else "",
        "current_semester": (profile.current_semester or "") if eligible else "",
        "target_cluster": (profile.target_cluster or "") if profile else "",
        "self_assessed_skills": list(profile.self_assessed_skills) if profile else [],
        "goals": list(profile.goals) if profile else [],
        "constraints": list(profile.constraints) if profile else [],
        "consent": {"store_memory": False},
    }


async def get_profile(session: AsyncSession, user_id: str) -> UserProfile | None:
    return await session.get(UserProfile, user_id)


async def save_profile(session: AsyncSession, user_id: str, data: ProfileIn) -> UserProfile:
    profile = await session.get(UserProfile, user_id)
    if profile is None:
        profile = UserProfile(user_id=user_id)
        session.add(profile)
    elif not set(AFFILIATION_FIELDS).intersection(data.model_fields_set):
        preserved = {field: getattr(profile, field) for field in AFFILIATION_FIELDS}
        if profile.university and "current_semester" not in data.model_fields_set:
            preserved["current_semester"] = profile.current_semester
        try:
            data = ProfileIn.model_validate({**data.model_dump(), **preserved})
        except ValidationError as exc:
            raise AppError("Check your university, faculty and semester selection.",
                           code="invalid_academic_profile", status_code=422) from exc
    for field in AFFILIATION_FIELDS:
        setattr(profile, field, getattr(data, field))
    profile.current_semester = data.current_semester
    profile.target_cluster = data.target_cluster
    profile.self_assessed_skills = data.self_assessed_skills
    profile.goals = data.goals
    profile.constraints = data.constraints
    await session.commit()
    return profile


async def sync_profile(
    advisor: AdvisorClient, redis: Redis, user_id: str, profile: UserProfile | None
) -> bool:
    """Push the profile to the advisor (its copy is a cache). Never raises: the advisor is optional."""
    try:
        context = advisor_profile(profile)
        await advisor.upsert_profile(
            user_id=user_id,
            program_id=context["program_id"], current_semester=context["current_semester"],
            target_cluster=context["target_cluster"], skills=context["self_assessed_skills"],
            goals=context["goals"], constraints=context["constraints"], institution_id=context["institution_id"],
            curriculum_version=context["curriculum_version"],
        )
        await redis.set(SYNC_PREFIX + user_id, "1", ex=SYNC_TTL)
        return True
    except AdvisorUnavailable as exc:
        log.warning("profile sync failed: %s", exc)
        try:
            await redis.delete(SYNC_PREFIX + user_id)
        except Exception:  # noqa: BLE001
            pass
        return False


async def ensure_synced(advisor: AdvisorClient, redis: Redis, user_id: str, profile: UserProfile | None) -> None:
    """Lazy re-push before chatting when the flag is missing (first chat, TTL expiry, failed sync)."""
    try:
        if await redis.exists(SYNC_PREFIX + user_id):
            return
    except Exception:  # noqa: BLE001
        pass
    await sync_profile(advisor, redis, user_id, profile)


async def delete_account(session: AsyncSession, redis: Redis, advisor: AdvisorClient, user: User) -> None:
    """Database first (the source of truth), then the advisor; a failed advisor call is retried
    by a Celery task so the student's data does not linger there."""
    user_id = user.id
    await remove_account_cvs(session, user_id)
    await session.execute(delete(UserProfile).where(UserProfile.user_id == user_id))
    # Community posts stay so other people's discussions remain readable; they show "Deleted user".
    # (PostgreSQL would also do this through ON DELETE SET NULL.)
    for model in (CommunityTopic, CommunityReply):
        await session.execute(update(model).where(model.author_id == user_id).values(author_id=None))
    await session.delete(user)
    await session.commit()

    try:
        async for key in redis.scan_iter(match=f"chat:{user_id}:*"):
            await redis.delete(key)
        await redis.delete(SYNC_PREFIX + user_id)
    except Exception:  # noqa: BLE001
        log.warning("could not clear cached chat for deleted user")

    try:
        await advisor.delete_user(user_id)
    except AdvisorUnavailable as exc:
        log.warning("advisor delete failed (%s); queueing retry", exc)
        try:
            from workers.tasks.advisor import delete_user

            delete_user.delay(user_id)
        except Exception:  # noqa: BLE001
            log.error("could not queue advisor delete for user; manual cleanup needed")
