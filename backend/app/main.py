"""FitnessOS API application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.resources import Resources
from app.middleware.request_id import RequestIdMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.modules.health.router import router as health_router

logger = structlog.stdlib.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.resources = Resources.create(settings)
        logger.info("startup", environment=settings.environment, version=settings.app_version)
        try:
            yield
        finally:
            await app.state.resources.close()
            logger.info("shutdown")

    docs = settings.docs_enabled and not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        openapi_url=f"{settings.api_prefix}/openapi.json" if docs else None,
        docs_url=f"{settings.api_prefix}/docs" if docs else None,
        redoc_url=None,
    )

    # Middleware order: last added runs first → request id wraps everything.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-FOS-CSRF"],
        )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    # Container/infra probes hit /health/*; browsers go through Nginx at /api/v1/health/*.
    app.include_router(health_router, prefix="/health", include_in_schema=False)
    app.include_router(health_router, prefix=f"{settings.api_prefix}/health")

    return app


app = create_app()
