"""System tasks proving the worker + beat pipeline works end-to-end.

beat enqueues ``system.heartbeat`` every 30 s; a worker records a timestamp in Redis that
``/health/ready`` reports. ``system.ping`` is a request/response sanity check used by tests.
"""

import time

import redis

from app.background_tasks.celery_app import celery_app
from app.core.config import get_settings

WORKER_HEARTBEAT_KEY = "fos:system:worker_heartbeat"
WORKER_STALE_AFTER_SECONDS = 120


@celery_app.task(name="system.heartbeat", ignore_result=True)
def heartbeat() -> None:
    client = redis.Redis.from_url(get_settings().redis_url.get_secret_value())
    try:
        client.set(WORKER_HEARTBEAT_KEY, str(time.time()), ex=WORKER_STALE_AFTER_SECONDS * 5)
    finally:
        client.close()


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
