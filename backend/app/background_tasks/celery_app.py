"""Celery application: JSON-only serialization, explicit queues, beat schedule.

Run:  celery -A app.background_tasks.celery_app worker -Q default -l info
      celery -A app.background_tasks.celery_app beat -l info
"""

from celery import Celery
from celery.signals import setup_logging
from kombu import Queue

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()

celery_app = Celery(
    "fitnessos",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=["app.background_tasks.heartbeat"],
)

QUEUES = ("default", "notifications", "ai", "attendance", "reports")

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_default_queue="default",
    task_queues=[Queue(name) for name in QUEUES],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=300,
    task_soft_time_limit=240,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "worker-heartbeat": {
            "task": "system.heartbeat",
            "schedule": 30.0,
            "options": {"expires": 25},
        },
    },
)


@setup_logging.connect
def _configure_celery_logging(**_: object) -> None:
    configure_logging(settings.log_level, settings.log_json)
