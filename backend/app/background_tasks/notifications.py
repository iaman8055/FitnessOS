"""Notification delivery (every 20 s) and time-driven notifications (every minute). ADR-039."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings
from app.core.resources import Resources


async def _with_resources(fn: Callable[[Resources], Awaitable[dict[str, int]]]) -> dict[str, Any]:
    res = Resources.create(get_settings())
    try:
        return dict(await fn(res))
    finally:
        await res.close()


@celery_app.task(name="notifications.dispatch", acks_late=True)
def notifications_dispatch() -> dict[str, Any]:
    from app.modules.notifications.dispatch import dispatch_all

    return asyncio.run(_with_resources(dispatch_all))


@celery_app.task(name="notifications.scheduled", acks_late=True)
def notifications_scheduled() -> dict[str, Any]:
    from app.modules.notifications.scheduled import run_all

    return asyncio.run(_with_resources(run_all))
