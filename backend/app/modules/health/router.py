"""Liveness and readiness endpoints.

- ``/health/live``: the process is up (no dependencies touched). Used by container healthchecks.
- ``/health/ready``: PostgreSQL, Redis and object storage are reachable. 503 if any required
  dependency fails. Worker heartbeat is reported for information but does not fail readiness.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Response

from app.background_tasks.heartbeat import WORKER_HEARTBEAT_KEY, WORKER_STALE_AFTER_SECONDS
from app.core.resources import Resources, get_resources
from app.modules.health.schemas import CheckResult, LiveResponse, ReadyResponse

router = APIRouter(tags=["health"])
logger = structlog.stdlib.get_logger(__name__)


async def _run_check(
    name: str, fn: Callable[[], Awaitable[None]], expose: bool, limit_seconds: float
) -> CheckResult:
    start = time.perf_counter()
    try:
        async with asyncio.timeout(limit_seconds):
            await fn()
        return CheckResult(status="ok", latency_ms=round((time.perf_counter() - start) * 1000, 2))
    except Exception as exc:  # health checks must report, never raise
        logger.warning("readiness_check_failed", check=name, error=type(exc).__name__)
        return CheckResult(
            status="fail",
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
            error=f"{type(exc).__name__}: {exc}"[:300] if expose else None,
        )


async def _worker_status(res: Resources) -> CheckResult:
    try:
        raw = await res.redis.get(WORKER_HEARTBEAT_KEY)
    except Exception:
        return CheckResult(status="unknown")
    if raw is None:
        return CheckResult(status="unknown")
    age = time.time() - float(raw)
    return CheckResult(
        status="ok" if age <= WORKER_STALE_AFTER_SECONDS else "stale",
        age_seconds=round(age, 1),
    )


@router.get("/live", response_model=LiveResponse)
async def live(res: Annotated[Resources, Depends(get_resources)]) -> LiveResponse:
    return LiveResponse(status="ok", version=res.settings.app_version)


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse, "description": "A required dependency is down"}},
)
async def ready(
    response: Response, res: Annotated[Resources, Depends(get_resources)]
) -> ReadyResponse:
    expose = not res.settings.is_production
    timeout = res.settings.health_check_timeout_seconds

    async def redis_ping() -> None:
        await res.redis.ping()

    database, redis, storage, worker = await asyncio.gather(
        _run_check("database", res.db.ping, expose, timeout),
        _run_check("redis", redis_ping, expose, timeout),
        _run_check("storage", res.storage.ping, expose, timeout),
        _worker_status(res),
    )
    healthy = all(c.status == "ok" for c in (database, redis, storage))
    if not healthy:
        response.status_code = 503
    return ReadyResponse(
        status="ok" if healthy else "degraded",
        version=res.settings.app_version,
        environment=res.settings.environment,
        checks={"database": database, "redis": redis, "storage": storage, "worker": worker},
    )
