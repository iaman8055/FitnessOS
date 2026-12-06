"""Hourly SaaS subscription lifecycle (trials, renewals, overdue → past_due → expired)."""

import asyncio
from dataclasses import asdict
from typing import Any

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources


async def _run() -> dict[str, Any]:
    from app.modules.subscriptions.service import SubscriptionService

    res = Resources.create(get_settings())
    try:
        return asdict(await SubscriptionService(res).run_lifecycle())
    finally:
        await res.close()


@celery_app.task(name="subscriptions.run_lifecycle", acks_late=True)
def run_lifecycle() -> dict[str, Any]:
    # Each run gets a fresh event loop and connection pool (Celery workers are synchronous).
    return asyncio.run(_run())
