"""Celery application: JSON-only serialization, explicit queues, beat schedule.

Run:  celery -A app.background_tasks.celery_app worker -Q default -l info
      celery -A app.background_tasks.celery_app beat -l info
"""

import ssl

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
    include=[
        "app.background_tasks.heartbeat",
        "app.background_tasks.subscriptions",
        "app.background_tasks.memberships",
        "app.background_tasks.ai",
        "app.background_tasks.attendance",
        "app.background_tasks.analytics",
        "app.background_tasks.notifications",
        "app.background_tasks.reports",
    ],
)

QUEUES = ("default", "notifications", "ai", "attendance", "reports")

# Managed Redis (Upstash, Redis Cloud, ...) uses rediss:// (TLS). Celery refuses to publish over
# it unless certificate checking is set explicitly, so verify certificates unless the URL says
# otherwise (?ssl_cert_reqs=...).
_TLS = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
if settings.broker_url.startswith("rediss://") and "ssl_cert_reqs" not in settings.broker_url:
    celery_app.conf.broker_use_ssl = _TLS
if (
    settings.result_backend.startswith("rediss://")
    and "ssl_cert_reqs" not in settings.result_backend
):
    celery_app.conf.redis_backend_use_ssl = _TLS

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_default_queue="default",
    task_routes={
        "ai.*": {"queue": "ai"},
        "attendance.*": {"queue": "attendance"},
        "analytics.*": {"queue": "reports"},
        "notifications.*": {"queue": "notifications"},
        "reports.*": {"queue": "reports"},
    },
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
        "subscription-lifecycle": {
            "task": "subscriptions.run_lifecycle",
            "schedule": 3600.0,
            "options": {"expires": 3000},
        },
        "membership-daily": {
            "task": "memberships.daily",
            "schedule": 3600.0,
            "options": {"expires": 3000},
        },
        "attendance-sweep": {
            "task": "attendance.sweep",
            "schedule": 60.0,
            "options": {"expires": 55},
        },
        "attendance-retention": {
            "task": "attendance.retention",
            "schedule": 6 * 3600.0,
            "options": {"expires": 3600},
        },
        "analytics-rollup": {
            "task": "analytics.rollup",
            "schedule": 120.0,
            "options": {"expires": 110},
        },
        "analytics-reconcile": {
            "task": "analytics.reconcile",
            "schedule": 6 * 3600.0,
            "options": {"expires": 3600},
        },
        "ai-maintenance": {
            "task": "ai.maintenance",
            "schedule": 900.0,
            "options": {"expires": 800},
        },
        "notifications-dispatch": {
            "task": "notifications.dispatch",
            "schedule": 20.0,
            "options": {"expires": 18},
        },
        "notifications-scheduled": {
            "task": "notifications.scheduled",
            "schedule": 60.0,
            "options": {"expires": 55},
        },
        "reports-maintenance": {
            "task": "reports.maintenance",
            "schedule": 300.0,
            "options": {"expires": 280},
        },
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
