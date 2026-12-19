"""Attendance rollups (``reports`` queue): drain days marked dirty by attendance writers, a
reconcile pass over recent days, and per-gym backfills after settings/time-zone changes."""

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import select

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources

logger = structlog.stdlib.get_logger(__name__)

RECONCILE_DAYS = 3


async def _rollup() -> dict[str, Any]:
    from app.modules.analytics.rollup import drain_dirty

    res = Resources.create(get_settings())
    try:
        return await drain_dirty(res)
    finally:
        await res.close()


@celery_app.task(name="analytics.rollup", acks_late=True)
def rollup() -> dict[str, Any]:
    return asyncio.run(_rollup())


async def _reconcile() -> dict[str, Any]:
    from app.core.dates import local_today
    from app.modules.analytics.rollup import rebuild_days
    from app.modules.tenants.models import Gym, GymStatus

    res = Resources.create(get_settings())
    totals = {"gyms": 0, "days": 0, "errors": 0}
    try:
        async with res.db.global_transaction() as s:
            gyms = list(
                (
                    await s.execute(
                        select(Gym.id, Gym.timezone).where(Gym.status != GymStatus.CLOSED)
                    )
                )
                .tuples()
                .all()
            )
        for gym_id, tz in gyms:
            today = local_today(tz)
            try:
                async with res.db.tenant_transaction(gym_id) as s:
                    totals["days"] += await rebuild_days(
                        s, gym_id, [today - timedelta(days=i) for i in range(RECONCILE_DAYS)]
                    )
                totals["gyms"] += 1
            except Exception:
                logger.exception("analytics_reconcile_failed", gym_id=str(gym_id))
                totals["errors"] += 1
        return totals
    finally:
        await res.close()


@celery_app.task(name="analytics.reconcile", acks_late=True)
def reconcile() -> dict[str, Any]:
    return asyncio.run(_reconcile())


async def _rebuild_gym(gym_id: str, days: int) -> dict[str, Any]:
    from app.modules.analytics.rollup import rebuild_recent

    res = Resources.create(get_settings())
    try:
        return {"days": await rebuild_recent(res, uuid.UUID(gym_id), days)}
    finally:
        await res.close()


@celery_app.task(name="analytics.rebuild_gym", acks_late=True)
def rebuild_gym(gym_id: str, days: int = 400) -> dict[str, Any]:
    return asyncio.run(_rebuild_gym(gym_id, days))
