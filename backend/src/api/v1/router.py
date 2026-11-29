from fastapi import APIRouter

from api.v1.endpoints import admin, advisor, analytics, auth, community, health, jobs, users

api_router = APIRouter(prefix="/api/v1")
for module in (health, auth, users, jobs, analytics, advisor, community, admin):
    api_router.include_router(module.router)
