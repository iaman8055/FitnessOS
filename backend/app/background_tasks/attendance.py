"""Attendance processing (``attendance`` queue): per-gym processing queued by ingestion, a
one-minute sweep that picks up anything left pending, and raw-event retention."""

import asyncio
import uuid
from typing import Any

import structlog
from sqlalchemy import select

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources

logger = structlog.stdlib.get_logger(__name__)


async def _process(gym_id: str) -> dict[str, Any]:
    from app.modules.attendance.processing import process_gym

    res = Resources.create(get_settings())
    try:
        return await process_gym(res, uuid.UUID(gym_id))
    finally:
        await res.close()


@celery_app.task(name="attendance.process_gym", acks_late=True)
def process_gym_task(gym_id: str) -> dict[str, Any]:
    return asyncio.run(_process(gym_id))


async def _gyms(res: Resources) -> list[uuid.UUID]:
    from app.modules.tenants.models import Gym, GymStatus

    async with res.db.global_transaction() as s:
        return list(await s.scalars(select(Gym.id).where(Gym.status != GymStatus.CLOSED)))


async def _sweep() -> dict[str, Any]:
    from app.modules.attendance.processing import pending_count, process_gym

    res = Resources.create(get_settings())
    totals: dict[str, Any] = {"gyms": 0, "processed": 0, "errors": 0}
    try:
        for gym_id in await _gyms(res):
            try:
                async with res.db.tenant_transaction(gym_id) as s:
                    if not await pending_count(s, gym_id):
                        continue
                r = await process_gym(res, gym_id)
                totals["gyms"] += 1
                totals["processed"] += int(r["processed"]) + int(r["duplicates"])
            except Exception:
                logger.exception("attendance_sweep_failed", gym_id=str(gym_id))
                totals["errors"] += 1
        return totals
    finally:
        await res.close()


@celery_app.task(name="attendance.sweep", acks_late=True)
def sweep() -> dict[str, Any]:
    return asyncio.run(_sweep())


async def _retention() -> dict[str, Any]:
    from app.modules.attendance.processing import purge_raw_events
    from app.modules.tenants.models import Gym
    from app.modules.tenants.settings import load_settings

    res = Resources.create(get_settings())
    purged = 0
    try:
        for gym_id in await _gyms(res):
            try:
                async with res.db.tenant_transaction(gym_id) as s:
                    gym = await s.get_one(Gym, gym_id)
                    days = load_settings(gym.settings).raw_event_retention_days
                    purged += await purge_raw_events(s, gym_id, days)
            except Exception:
                logger.exception("attendance_retention_failed", gym_id=str(gym_id))
        return {"purged": purged}
    finally:
        await res.close()


@celery_app.task(name="attendance.retention", acks_late=True)
def retention() -> dict[str, Any]:
    return asyncio.run(_retention())
