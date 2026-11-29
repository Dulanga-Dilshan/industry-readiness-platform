from fastapi import APIRouter, Response

from api.deps import AdvisorDep, CurrentUser, DbDep, RedisDep
from schemas.user import ProfileIn, ProfileOut, UserOut
from services import user_service

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return user


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user: CurrentUser, db: DbDep) -> ProfileOut:
    profile = await user_service.get_profile(db, user.id)
    return ProfileOut.model_validate(profile) if profile else ProfileOut()


@router.put("/profile", response_model=ProfileOut)
async def put_profile(
    body: ProfileIn, user: CurrentUser, db: DbDep, redis: RedisDep, advisor: AdvisorDep
) -> ProfileOut:
    """Replaces the profile and pushes it to the advisor. If the advisor is down the save still
    succeeds; the profile is pushed again on the next chat."""
    profile = await user_service.save_profile(db, user.id, body)
    await user_service.sync_profile(advisor, redis, user.id, profile)
    return ProfileOut.model_validate(profile)


@router.delete("", status_code=204)
async def delete_me(user: CurrentUser, db: DbDep, redis: RedisDep, advisor: AdvisorDep) -> Response:
    """Deletes the account and the private data stored about the student, here and in the advisor.
    Community posts are kept without an author and shown as "Deleted user"."""
    await user_service.delete_account(db, redis, advisor, user)
    return Response(status_code=204)
