"""Raw punches → visits (ARCHITECTURE §10).

For each pending event, in punch order: map the device user ref to a member (device-specific
enrolment first, then gym-wide), never guessing; merge punches inside the gym's duplicate
window into one visit; with in/out devices, close the open visit on an "out" punch. Unknown
refs stay ``unmapped`` until staff resolve them, then they are re-processed.
"""

import uuid
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.resources import Resources
from app.modules.analytics.rollup import mark_dirty
from app.modules.attendance.models import (
    AttendanceRecord,
    BiometricDevice,
    BiometricEnrollment,
    RawAttendanceEvent,
)
from app.modules.members.models import Member
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import load_settings

BATCH = 2000
MAX_VISIT = timedelta(hours=16)


@dataclass(slots=True)
class ProcessSummary:
    processed: int = 0
    duplicates: int = 0
    unmapped: int = 0
    invalid: int = 0
    skipped_locked: bool = False


async def process_gym(res: Resources, gym_id: uuid.UUID) -> dict[str, int | bool]:
    summary = ProcessSummary()
    touched: set[date] = set()
    async with res.db.tenant_transaction(gym_id) as s:
        locked = await s.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"attendance:{gym_id}"},
        )
        if not locked:
            summary.skipped_locked = True
            return asdict(summary)
        await _process(s, gym_id, summary, touched)
    await mark_dirty(res.redis, gym_id, touched)
    return asdict(summary)


async def _process(
    s: AsyncSession, gym_id: uuid.UUID, summary: ProcessSummary, touched: set[date]
) -> None:
    gym = await s.get_one(Gym, gym_id)
    tz = ZoneInfo(gym.timezone)
    window = timedelta(minutes=load_settings(gym.settings).attendance_duplicate_window_minutes)
    events = list(
        await s.scalars(
            select(RawAttendanceEvent)
            .where(
                RawAttendanceEvent.gym_id == gym_id,
                RawAttendanceEvent.processing_status == "pending",
            )
            .order_by(RawAttendanceEvent.punched_at)
            .limit(BATCH)
            .with_for_update(skip_locked=True)
        )
    )
    if not events:
        return
    devices = {
        d.id: d
        for d in await s.scalars(
            select(BiometricDevice).where(
                BiometricDevice.gym_id == gym_id,
                BiometricDevice.id.in_({e.device_id for e in events}),
            )
        )
    }
    refs = {e.device_user_ref for e in events}
    mapping: dict[tuple[uuid.UUID | None, str], uuid.UUID] = {}
    for en in await s.scalars(
        select(BiometricEnrollment).where(
            BiometricEnrollment.gym_id == gym_id, BiometricEnrollment.device_user_ref.in_(refs)
        )
    ):
        mapping[(en.device_id, en.device_user_ref)] = en.member_id
    member_ids = set(mapping.values())
    archived = (
        set(
            await s.scalars(
                select(Member.id).where(
                    Member.gym_id == gym_id,
                    Member.id.in_(member_ids),
                    Member.deleted_at.is_not(None),
                )
            )
        )
        if member_ids
        else set()
    )
    now = utcnow()
    for e in events:
        device = devices[e.device_id]
        member_id = mapping.get((e.device_id, e.device_user_ref)) or mapping.get(
            (None, e.device_user_ref)
        )
        e.processed_at = now
        if member_id is None:
            e.processing_status = "unmapped"
            summary.unmapped += 1
            continue
        if member_id in archived:
            e.processing_status, e.note = "invalid", "Member is archived"
            summary.invalid += 1
            continue
        direction = e.direction if device.direction_mode == "in_out" else "in"
        if direction == "out":
            open_visit: AttendanceRecord | None = await s.scalar(
                select(AttendanceRecord)
                .where(
                    AttendanceRecord.gym_id == gym_id,
                    AttendanceRecord.member_id == member_id,
                    AttendanceRecord.branch_id == device.branch_id,
                    AttendanceRecord.voided_at.is_(None),
                    AttendanceRecord.check_in_at <= e.punched_at,
                    AttendanceRecord.check_in_at > e.punched_at - MAX_VISIT,
                )
                .order_by(AttendanceRecord.check_in_at.desc())
                .limit(1)
            )
            if open_visit is None:
                e.processing_status, e.note = "invalid", "Check-out without a check-in"
                summary.invalid += 1
                continue
            if open_visit.check_out_at is None or open_visit.check_out_at < e.punched_at:
                open_visit.check_out_at = e.punched_at
                touched.add(open_visit.local_date)
                touched.add(e.punched_at.astimezone(tz).date())
            open_visit.source_event_ids = [*open_visit.source_event_ids, e.id]
            e.processing_status, e.attendance_record_id = "processed", open_visit.id
            summary.processed += 1
            continue
        near: AttendanceRecord | None = await s.scalar(
            select(AttendanceRecord)
            .where(
                AttendanceRecord.gym_id == gym_id,
                AttendanceRecord.member_id == member_id,
                AttendanceRecord.branch_id == device.branch_id,
                AttendanceRecord.voided_at.is_(None),
                AttendanceRecord.check_in_at >= e.punched_at - window,
                AttendanceRecord.check_in_at <= e.punched_at + window,
            )
            .limit(1)
        )
        if near is not None:
            if e.punched_at < near.check_in_at:  # late-arriving earlier punch
                touched.add(near.local_date)
                near.check_in_at = e.punched_at
                near.local_date = e.punched_at.astimezone(tz).date()
                touched.add(near.local_date)
            near.source_event_ids = [*near.source_event_ids, e.id]
            e.processing_status, e.attendance_record_id = "duplicate", near.id
            summary.duplicates += 1
            continue
        record = AttendanceRecord(
            gym_id=gym_id,
            branch_id=device.branch_id,
            member_id=member_id,
            check_in_at=e.punched_at,
            local_date=e.punched_at.astimezone(tz).date(),
            source="device",
            device_id=device.id,
            source_event_ids=[e.id],
        )
        s.add(record)
        await s.flush()
        touched.add(record.local_date)
        e.processing_status, e.attendance_record_id = "processed", record.id
        summary.processed += 1


async def requeue_unmapped(
    s: AsyncSession, gym_id: uuid.UUID, device_id: uuid.UUID | None, ref: str
) -> int:
    """Mark a ref's unmapped events pending again (after an enrolment was added)."""
    q = (
        update(RawAttendanceEvent)
        .where(
            RawAttendanceEvent.gym_id == gym_id,
            RawAttendanceEvent.device_user_ref == ref,
            RawAttendanceEvent.processing_status == "unmapped",
        )
        .values(processing_status="pending", processed_at=None)
    )
    if device_id is not None:
        q = q.where(RawAttendanceEvent.device_id == device_id)
    result = await s.execute(q)
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def purge_raw_events(s: AsyncSession, gym_id: uuid.UUID, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    result = await s.execute(
        delete(RawAttendanceEvent).where(
            RawAttendanceEvent.gym_id == gym_id,
            RawAttendanceEvent.punched_at < cutoff,
            RawAttendanceEvent.processing_status != "pending",
        )
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def pending_count(s: AsyncSession, gym_id: uuid.UUID) -> int:
    return int(
        await s.scalar(
            select(func.count()).where(
                RawAttendanceEvent.gym_id == gym_id,
                RawAttendanceEvent.processing_status == "pending",
            )
        )
        or 0
    )
