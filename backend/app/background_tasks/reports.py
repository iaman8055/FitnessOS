"""Report exports (on demand) and their housekeeping (every 5 minutes). ADR-040."""

import asyncio
import uuid
from typing import Any

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources


async def _export(export_id: str, gym_id: str | None) -> str:
    from app.modules.reports.service import ReportService

    res = Resources.create(get_settings())
    try:
        return await ReportService(res).process(
            uuid.UUID(export_id), uuid.UUID(gym_id) if gym_id else None
        )
    finally:
        await res.close()


async def _maintain() -> dict[str, Any]:
    from app.modules.reports.maintenance import maintain

    res = Resources.create(get_settings())
    try:
        return dict(await maintain(res))
    finally:
        await res.close()


@celery_app.task(name="reports.export", acks_late=True, time_limit=600, soft_time_limit=540)
def report_export(export_id: str, gym_id: str | None) -> str:
    return asyncio.run(_export(export_id, gym_id))


@celery_app.task(name="reports.maintenance", acks_late=True)
def reports_maintenance() -> dict[str, Any]:
    return asyncio.run(_maintain())
