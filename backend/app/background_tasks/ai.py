"""AI draft generation (``ai`` queue) and periodic maintenance: stuck requests are failed and
request/response payloads are deleted after the retention period."""

import asyncio
import uuid
from typing import Any

import structlog
from sqlalchemy import select

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources

logger = structlog.stdlib.get_logger(__name__)


async def _generate(request_id: str, gym_id: str) -> str:
    from app.modules.ai_plans.service import AiService

    res = Resources.create(get_settings())
    try:
        return await AiService(res).run(uuid.UUID(request_id), uuid.UUID(gym_id))
    finally:
        await res.close()


@celery_app.task(name="ai.generate", acks_late=True, soft_time_limit=280, time_limit=300)
def generate(request_id: str, gym_id: str) -> str:
    return asyncio.run(_generate(request_id, gym_id))


async def _maintenance() -> dict[str, Any]:
    from app.modules.ai_plans.service import AiService
    from app.modules.tenants.models import Gym

    res = Resources.create(get_settings())
    totals = {"gyms": 0, "stale": 0, "purged": 0, "errors": 0}
    try:
        async with res.db.global_transaction() as s:
            gym_ids = list(await s.scalars(select(Gym.id)))
        service = AiService(res)
        for gym_id in gym_ids:
            try:
                r = await service.maintain_gym(gym_id)
                totals["gyms"] += 1
                totals["stale"] += r["stale"]
                totals["purged"] += r["purged"]
            except Exception:
                logger.exception("ai_maintenance_failed", gym_id=str(gym_id))
                totals["errors"] += 1
        return totals
    finally:
        await res.close()


@celery_app.task(name="ai.maintenance", acks_late=True)
def maintenance() -> dict[str, Any]:
    return asyncio.run(_maintenance())
