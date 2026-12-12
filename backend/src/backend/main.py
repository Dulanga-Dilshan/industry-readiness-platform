import logging
from contextlib import asynccontextmanager

import grpc
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from api.v1.router import api_router
from core.config import get_settings
from core.exceptions import register_exception_handlers
from core.logging import setup_logging
from core.metrics import instrument_http_metrics
from db.redis import create_redis
from db.session import create_engine, create_session_factory
from proto import advisor_pb2_grpc
from services.auth_service import seed_admin
from services.grpc.advisor_client import AdvisorClient, AdvisorUnavailable
from services.grpc.market_server import MarketDataServicer
from services.grpc.job_index_server import JobIndexServicer
from proto import jobs_pb2_grpc
from services.grpc.scraper_client import ScraperClient
from services.health_service import HealthService
from services.settings_service import SettingsService

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging()

    engine = create_engine()
    redis = create_redis()
    session_factory = create_session_factory(engine)
    scraper = ScraperClient(settings.scraper_url)
    advisor = AdvisorClient(settings.advisor_url, settings.advisor_service_secret, settings.advisor_admin_key)
    timeout = settings.health_timeout_seconds

    async def check_postgres() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.redis = redis
    app.state.scraper = scraper
    app.state.advisor = advisor
    app.state.settings_service = SettingsService(session_factory, redis)
    app.state.health_service = HealthService(
        checks={
            "postgres": check_postgres,
            "redis": redis.ping,
            "scraper": lambda: scraper.check_health(timeout),
            "advisor": lambda: advisor.check_health(timeout),
        },
        redis=redis,
        cache_seconds=settings.health_cache_seconds,
    )
    try:
        await seed_admin(session_factory)
    except Exception:  # noqa: BLE001 - e.g. migrations not applied yet; do not stop the API
        log.exception("could not seed the admin account")
    market_grpc = grpc.aio.server()
    advisor_pb2_grpc.add_MarketDataServiceServicer_to_server(
        MarketDataServicer(session_factory, settings.advisor_service_secret), market_grpc
    )
    jobs_pb2_grpc.add_JobIndexServiceServicer_to_server(
        JobIndexServicer(session_factory, settings.scraper_job_index_secret), market_grpc
    )
    try:
        market_grpc.add_insecure_port(settings.market_grpc_bind)
        await market_grpc.start()
        yield
    finally:
        await market_grpc.stop(2)
        await scraper.close()
        await advisor.close()
        await redis.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Industry Readiness Platform API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Session-Id", "Retry-After"],
    )
    register_exception_handlers(app)

    @app.exception_handler(AdvisorUnavailable)
    async def _advisor_down(_: Request, exc: AdvisorUnavailable) -> JSONResponse:
        return JSONResponse(
            {"code": "advisor_unavailable", "message": "the advisor is not available right now"},
            status_code=503,
        )

    app.include_router(api_router)
    instrument_http_metrics(app)
    return app


app = create_app()
