"""Hourly run of the per-gym membership maintenance (idempotent, gym-local dates)."""

import asyncio
from dataclasses import asdict
from typing import Any

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources


async def _run() -> dict[str, Any]:
    from app.modules.memberships.daily import run_all

    res = Resources.create(get_settings())
    try:
        return asdict(await run_all(res))
    finally:
        await res.close()


@celery_app.task(name="memberships.daily", acks_late=True)
def membership_daily() -> dict[str, Any]:
    return asyncio.run(_run())
