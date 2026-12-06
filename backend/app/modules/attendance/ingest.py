"""Device-facing ingestion: authenticate, store raw punches idempotently, acknowledge.

"Dumb and durable" (ARCHITECTURE §10): nothing here maps members or merges visits, so a slow
processing step can never make a device retry or lose punches. Processing is queued after
the commit (``attendance.process_gym``).
"""

import asyncio
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.resources import Resources
from app.integrations.biometric.base import Punch
from app.modules.attendance.models import (
    BiometricDevice,
    DeviceSyncLog,
    IntegrationCredential,
    RawAttendanceEvent,
)
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import load_settings

logger = structlog.stdlib.get_logger(__name__)

TOKEN_PREFIX = "fosa_"  # noqa: S105 (public prefix, not a secret)
FUTURE_SKEW = timedelta(minutes=10)


def new_agent_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def token_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def serial_key(serial: str) -> str:
    return f"sn:{serial.strip().upper()}"


@dataclass(frozen=True, slots=True)
class Credential:
    id: uuid.UUID
    gym_id: uuid.UUID
    subject_id: uuid.UUID


async def resolve_credential(res: Resources, kind: str, lookup_key: str) -> Credential | None:
    async with res.db.global_transaction() as s:
        cred: IntegrationCredential | None = await s.scalar(
            select(IntegrationCredential).where(
                IntegrationCredential.lookup_key == lookup_key,
                IntegrationCredential.kind == kind,
                IntegrationCredential.revoked_at.is_(None),
            )
        )
        if cred is None:
            return None
        now = utcnow()
        if cred.last_used_at is None or now - cred.last_used_at > timedelta(minutes=1):
            cred.last_used_at = now
        return Credential(cred.id, cred.gym_id, cred.subject_id)


@dataclass(slots=True)
class StoreResult:
    new: int = 0
    duplicates: int = 0
    rejected: int = 0


def to_utc(at: datetime, tz: ZoneInfo) -> datetime:
    """Naive timestamps are the device's wall clock in ``tz``."""
    if at.tzinfo is None:
        return at.replace(tzinfo=tz).astimezone(UTC)
    return at.astimezone(UTC)


async def store_punches(
    s: AsyncSession,
    device: BiometricDevice,
    punches: list[Punch],
    source: str,
    *,
    agent_id: uuid.UUID | None = None,
) -> StoreResult:
    """Insert raw events (ON CONFLICT DO NOTHING on the event identity) and log the sync."""
    gym = await s.get_one(Gym, device.gym_id)
    tz = ZoneInfo(device.timezone or gym.timezone)
    retention = load_settings(gym.settings).raw_event_retention_days
    now = utcnow()
    oldest = now - timedelta(days=retention)
    result = StoreResult()
    rows = []
    seen: set[tuple[str, datetime, str]] = set()
    for p in punches:
        at = to_utc(p.punched_at, tz)
        if at > now + FUTURE_SKEW or at < oldest:
            result.rejected += 1
            continue
        identity = (p.device_user_ref, at, p.direction)
        if identity in seen:
            result.duplicates += 1
            continue
        seen.add(identity)
        rows.append(
            {
                "id": uuid.uuid4(),
                "gym_id": device.gym_id,
                "device_id": device.id,
                "source": source,
                "device_user_ref": p.device_user_ref,
                "punched_at": at,
                "direction": p.direction,
                "verify_mode": p.verify_mode,
                "payload": p.raw or None,
                "processing_status": "pending",
            }
        )
    if rows:
        inserted = (
            await s.execute(
                insert(RawAttendanceEvent)
                .values(rows)
                .on_conflict_do_nothing(constraint="uq_raw_attendance_events_identity")
                .returning(RawAttendanceEvent.id)
            )
        ).all()
        result.new = len(inserted)
        result.duplicates += len(rows) - len(inserted)
    await s.execute(
        update(BiometricDevice)
        .where(BiometricDevice.id == device.id, BiometricDevice.gym_id == device.gym_id)
        .values(last_seen_at=now, last_sync_at=now if punches else BiometricDevice.last_sync_at)
    )
    if punches:
        s.add(
            DeviceSyncLog(
                gym_id=device.gym_id,
                device_id=device.id,
                agent_id=agent_id,
                started_at=now,
                finished_at=utcnow(),
                events_received=len(punches),
                events_new=result.new,
                status="ok" if not result.rejected else "partial",
                error=f"{result.rejected} punch(es) outside the accepted time range"
                if result.rejected
                else None,
            )
        )
    return result


async def schedule_processing(res: Resources, gym_id: uuid.UUID) -> None:
    """Queue ``attendance.process_gym`` at most every few seconds per gym."""
    try:
        if not await res.redis.set(f"fos:att:queued:{gym_id}", "1", nx=True, ex=5):
            return
    except Exception:  # Redis down: the minute sweep still processes the events
        return
    from app.background_tasks.celery_app import celery_app

    try:
        await asyncio.to_thread(
            celery_app.send_task, "attendance.process_gym", args=[str(gym_id)], queue="attendance"
        )
    except Exception:
        logger.warning("attendance_enqueue_failed", gym_id=str(gym_id))
