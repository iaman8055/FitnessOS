"""Rebuild attendance rollups from ``attendance_records`` (ADR-036).

Writers (device processing, manual check-in, void) call ``mark_dirty`` with the local dates they
touched; the ``analytics.rollup`` job pops those and rebuilds each day from scratch in one
transaction (delete + insert), so a rollup always equals a fresh aggregate of its source rows.
``analytics.reconcile`` rebuilds the last few days of every gym as a safety net, and
``rebuild_recent`` backfills after a settings or time-zone change.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import structlog
from redis.asyncio import Redis
from sqlalchemy import Date, bindparam, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.resources import Resources
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import load_settings

logger = structlog.stdlib.get_logger(__name__)

DIRTY_KEY = "analytics:dirty"
# Longest visit that can spill into a day from earlier (matches attendance processing).
MAX_VISIT = timedelta(hours=16)
CHUNK = 31

_DELETE = [
    text(
        "DELETE FROM attendance_hourly_stats "
        "WHERE gym_id = CAST(:gym AS uuid) AND local_date = ANY(:days)"
    ).bindparams(bindparam("days", type_=ARRAY(Date))),
    text(
        "DELETE FROM attendance_daily_stats "
        "WHERE gym_id = CAST(:gym AS uuid) AND local_date = ANY(:days)"
    ).bindparams(bindparam("days", type_=ARRAY(Date))),
]

# Local hour slots → UTC bounds; a visit counts as "present" in every slot it overlaps and as a
# check-in in the slot its check-in falls in. Voided visits never count.
_HOURLY = text(
    """
    WITH days AS (SELECT unnest(:days) AS d),
    slots AS (
      SELECT d AS local_date, h AS hour,
             ((d + make_interval(hours => h))::timestamp AT TIME ZONE :tz) AS s0,
             ((d + make_interval(hours => h + 1))::timestamp AT TIME ZONE :tz) AS s1
      FROM days CROSS JOIN generate_series(0, 23) AS h
    ),
    v AS (
      SELECT branch_id, member_id, check_in_at AS a,
             COALESCE(check_out_at, check_in_at + make_interval(mins => :assumed)) AS b,
             check_out_at IS NOT NULL AS measured
      FROM attendance_records
      WHERE gym_id = CAST(:gym AS uuid) AND voided_at IS NULL
        AND check_in_at >= :lo AND check_in_at < :hi
    )
    INSERT INTO attendance_hourly_stats
      (id, gym_id, branch_id, local_date, hour, check_ins, unique_members, present_est,
       present_measured, computed_at)
    SELECT gen_random_uuid(), CAST(:gym AS uuid), v.branch_id, sl.local_date, sl.hour,
           count(*) FILTER (WHERE v.a >= sl.s0 AND v.a < sl.s1),
           count(DISTINCT v.member_id) FILTER (WHERE v.a >= sl.s0 AND v.a < sl.s1),
           count(*),
           count(*) FILTER (WHERE v.measured),
           now()
    FROM slots sl JOIN v ON v.a < sl.s1 AND v.b > sl.s0
    GROUP BY v.branch_id, sl.local_date, sl.hour
    """
).bindparams(bindparam("days", type_=ARRAY(Date)))

_DAILY = text(
    """
    INSERT INTO attendance_daily_stats
      (id, gym_id, branch_id, local_date, check_ins, unique_members, visits_with_checkout,
       measured_minutes, computed_at)
    SELECT gen_random_uuid(), CAST(:gym AS uuid), branch_id, local_date, count(*),
           count(DISTINCT member_id),
           count(*) FILTER (WHERE check_out_at IS NOT NULL),
           COALESCE(round(sum(extract(epoch FROM check_out_at - check_in_at) / 60)
                    FILTER (WHERE check_out_at IS NOT NULL)), 0)::int,
           now()
    FROM attendance_records
    WHERE gym_id = CAST(:gym AS uuid) AND voided_at IS NULL AND local_date = ANY(:days)
    GROUP BY branch_id, local_date
    """
).bindparams(bindparam("days", type_=ARRAY(Date)))


async def mark_dirty(redis: Redis, gym_id: uuid.UUID, days: Iterable[date]) -> None:
    """Best effort: a lost mark is picked up by the reconcile job."""
    members = {f"{gym_id}|{d.isoformat()}" for d in days}
    if not members:
        return
    try:
        await redis.sadd(DIRTY_KEY, *members)
    except Exception:
        logger.warning("analytics_mark_dirty_failed", gym_id=str(gym_id), days=len(members))


async def rebuild_days(s: AsyncSession, gym_id: uuid.UUID, days: Iterable[date]) -> int:
    """Recompute both rollups for the given local dates. Caller owns the tenant transaction."""
    wanted = sorted(set(days))
    if not wanted:
        return 0
    await s.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"analytics:{gym_id}"},
    )
    gym = await s.get_one(Gym, gym_id)
    tz = ZoneInfo(gym.timezone)
    assumed = load_settings(gym.settings).attendance_assumed_visit_minutes
    for i in range(0, len(wanted), CHUNK):
        chunk = wanted[i : i + CHUNK]
        lo = datetime.combine(chunk[0], time(), tz) - MAX_VISIT
        hi = datetime.combine(chunk[-1] + timedelta(days=1), time(), tz) + timedelta(hours=1)
        params = {"gym": str(gym_id), "days": chunk}
        for stmt in _DELETE:
            await s.execute(stmt, params)
        await s.execute(
            _HOURLY, params | {"tz": gym.timezone, "assumed": assumed, "lo": lo, "hi": hi}
        )
        await s.execute(_DAILY, params)
    return len(wanted)


async def rebuild_recent(res: Resources, gym_id: uuid.UUID, days: int) -> int:
    """Rebuild the last ``days`` local dates that have attendance (backfill / settings change)."""
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get_one(Gym, gym_id)
        today = datetime.now(ZoneInfo(gym.timezone)).date()
        from app.modules.attendance.models import AttendanceRecord

        dates = list(
            await s.scalars(
                select(AttendanceRecord.local_date)
                .where(
                    AttendanceRecord.gym_id == gym_id,
                    AttendanceRecord.local_date > today - timedelta(days=days),
                )
                .distinct()
            )
        )
        # Days that now have no visits still need their old rows cleared.
        dates += list(
            await s.scalars(
                text(
                    "SELECT DISTINCT local_date FROM attendance_daily_stats "
                    "WHERE gym_id = CAST(:gym AS uuid) AND local_date > :since"
                ),
                {"gym": str(gym_id), "since": today - timedelta(days=days)},
            )
        )
        return await rebuild_days(s, gym_id, dates)


async def drain_dirty(res: Resources, batch: int = 500) -> dict[str, int]:
    """Pop dirty (gym, date) marks and rebuild them; failures are put back."""
    totals = {"gyms": 0, "days": 0, "errors": 0}
    while True:
        popped = await res.redis.spop(DIRTY_KEY, batch)
        if not popped:
            return totals
        by_gym: dict[uuid.UUID, set[date]] = defaultdict(set)
        for raw in popped:
            item = raw.decode() if isinstance(raw, bytes) else str(raw)
            try:
                gym_part, day_part = item.split("|", 1)
                by_gym[uuid.UUID(gym_part)].add(date.fromisoformat(day_part))
            except ValueError:
                continue
        for gym_id, dates in by_gym.items():
            try:
                async with res.db.tenant_transaction(gym_id) as s:
                    totals["days"] += await rebuild_days(s, gym_id, dates)
                totals["gyms"] += 1
            except Exception:
                logger.exception("analytics_rebuild_failed", gym_id=str(gym_id))
                totals["errors"] += 1
                await mark_dirty(res.redis, gym_id, dates)
        if totals["errors"] or len(popped) < batch:
            return totals


REBUILD_DAYS = 400


async def schedule_rebuild(gym_id: uuid.UUID, days: int = REBUILD_DAYS) -> None:
    """Queue a backfill (``analytics.rebuild_gym``) after a change that affects history."""
    import asyncio

    from app.background_tasks.celery_app import celery_app

    try:
        await asyncio.to_thread(
            celery_app.send_task, "analytics.rebuild_gym", args=[str(gym_id), days]
        )
    except Exception:
        logger.warning("analytics_rebuild_enqueue_failed", gym_id=str(gym_id))
