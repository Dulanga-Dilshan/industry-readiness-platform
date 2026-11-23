from fastapi import APIRouter, Response

from api.deps import HealthServiceDep
from schemas.health import LiveResponse, ReadyResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=LiveResponse)
async def liveness() -> LiveResponse:
    """The backend process is up. No dependencies are touched."""
    return LiveResponse()


@router.get("/ready", response_model=ReadyResponse)
async def readiness(service: HealthServiceDep, response: Response) -> ReadyResponse:
    """postgres, redis, scraper, advisor. 503 only when postgres or redis is down."""
    result = await service.readiness()
    if result.status == "down":
        response.status_code = 503
    return result
