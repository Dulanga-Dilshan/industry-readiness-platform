"""Internal market data RPCs for Advisor's existing read-only tools."""
import grpc

from api.deps import Principal
from api.v1.endpoints import analytics, jobs
from core.exceptions import AppError
from core.security import secrets_match
from proto import advisor_pb2 as pb
from proto import advisor_pb2_grpc as pbg


class MarketDataServicer(pbg.MarketDataServiceServicer):
    def __init__(self, session_factory, secret: str) -> None:
        self.session_factory = session_factory
        self.secret = secret

    async def Read(self, request, context):
        provided = dict(context.invocation_metadata()).get("x-service-secret")
        if not secrets_match(provided, self.secret):
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid service secret")
        try:
            async with self.session_factory() as db:
                result = await self._read(request, db)
            return pb.MarketDataResult(data_json=result.model_dump_json())
        except AppError as exc:
            status = {
                404: grpc.StatusCode.NOT_FOUND,
                422: grpc.StatusCode.INVALID_ARGUMENT,
                503: grpc.StatusCode.UNAVAILABLE,
            }.get(exc.status_code, grpc.StatusCode.INTERNAL)
            await context.abort(status, exc.message)

    async def _read(self, request, db):
        principal = Principal("service")
        window = request.window or ("1y" if request.tool == "get_demand_trend" else "6m")
        limit = request.limit if request.HasField("limit") else None
        days = request.posted_within_days if request.HasField("posted_within_days") else None
        def invalid(message: str) -> AppError:
            return AppError(message, status_code=422)

        if window not in {"24h", "30d", "6m", "1y"}:
            raise invalid("invalid market window")
        match request.tool:
            case "get_cluster_demand":
                return await analytics.cluster_demand(principal, db, window)
            case "get_top_skills":
                if limit is not None and not 1 <= limit <= 30:
                    raise invalid("invalid skill limit")
                return await analytics.top_skills(principal, db, request.cluster, window, limit or 15)
            case "get_demand_trend":
                return await analytics.demand_trend(principal, db, request.cluster, request.skill, window)
            case "search_jobs":
                if ((limit is not None and not 1 <= limit <= 20)
                        or (days is not None and not 1 <= days <= 365)
                        or len(request.query) > 120 or len(request.location) > 60):
                    raise invalid("invalid job search filters")
                return await jobs.list_jobs(principal, db, request.query, request.cluster, request.skills,
                                            request.location, days, limit or 10)
            case "get_job":
                return await jobs.get_job(request.key, principal, db)
            case _:
                raise invalid("unknown market tool")
