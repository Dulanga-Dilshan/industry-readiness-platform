import logging

from redis.asyncio import Redis
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from models.community import CommunityReply, CommunityTopic
from models.user import User, UserProfile
from schemas.user import ProfileIn
from services.cv_service import remove_account_cvs
from services.grpc.advisor_client import AdvisorClient, AdvisorUnavailable

log = logging.getLogger(__name__)
SYNC_PREFIX = "advisor:synced:"
SYNC_TTL = 3600  # re-push hourly: the advisor treats its copy as a cache and may have restarted


async def get_profile(session: AsyncSession, user_id: str) -> UserProfile | None:
    return await session.get(UserProfile, user_id)


async def save_profile(session: AsyncSession, user_id: str, data: ProfileIn) -> UserProfile:
    profile = await session.get(UserProfile, user_id)
    if profile is None:
        profile = UserProfile(user_id=user_id)
        session.add(profile)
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
        await advisor.upsert_profile(
            user_id=user_id,
            program_id=get_settings().program_id,
            current_semester=profile.current_semester if profile else None,
            target_cluster=profile.target_cluster if profile else None,
            skills=list(profile.self_assessed_skills) if profile else [],
            goals=list(profile.goals) if profile else [],
            constraints=list(profile.constraints) if profile else [],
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


async def ensure_synced(advisor: AdvisorClient, redis: Redis, session: AsyncSession, user_id: str) -> None:
    """Lazy re-push before chatting when the flag is missing (first chat, TTL expiry, failed sync)."""
    try:
        if await redis.exists(SYNC_PREFIX + user_id):
            return
    except Exception:  # noqa: BLE001
        pass
    await sync_profile(advisor, redis, user_id, await get_profile(session, user_id))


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
