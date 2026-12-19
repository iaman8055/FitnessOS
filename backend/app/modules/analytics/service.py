"""Peak-hour analytics (Phase 12, ADR-036).

Everything is read from the rollups, which are rebuilt from attendance records, so each number can
be reproduced by re-aggregating ``attendance_records``. Labels say what the numbers are:
check-ins are counted; "in the gym" is an estimate unless the branch's devices record exits.
Averages cover whole days only (today is shown separately) and start at the first recorded visit,
so a gym that started using attendance recently isn't averaged over empty weeks.
"""

import uuid
from collections import defaultdict
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import NotFoundError
from app.core.resources import Resources
from app.modules.analytics.models import AttendanceDailyStat, AttendanceHourlyStat
from app.modules.attendance.models import AttendanceRecord, BiometricDevice
from app.modules.members.models import Member
from app.modules.tenants.models import Branch, Gym
from app.modules.tenants.settings import load_settings
from app.security.context import RequestContext

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MIN_DAYS = 14
MIN_MEMBER_DAYS = 14
MIN_MEMBER_CHECK_INS = 100
MEMBER_WINDOW = 56
LIVE_WINDOW = timedelta(hours=4)


def _open_grid(hours_by_branch: list[dict[str, Any]]) -> tuple[bool, list[list[bool]]]:
    """[weekday][hour] → open in at least one branch. Unknown when no branch has hours set."""
    grid = [[False] * 24 for _ in range(7)]
    known = False
    for hours in hours_by_branch:
        for wd, key in enumerate(DAYS):
            for iv in hours.get(key) or []:
                known = True
                o_h, o_m = (int(x) for x in str(iv["open"]).split(":"))
                c_h, c_m = (int(x) for x in str(iv["close"]).split(":"))
                start, end = o_h * 60 + o_m, c_h * 60 + c_m
                for h in range(24):
                    if start < (h + 1) * 60 and end > h * 60:
                        grid[wd][h] = True
    return known, grid


def _level(relative: float) -> str:
    if relative < 0.34:
        return "quiet"
    return "moderate" if relative < 0.67 else "busy"


def _weekday_counts(start: date, end: date) -> list[int]:
    counts = [0] * 7
    if start > end:
        return counts
    total = (end - start).days + 1
    for i in range(7):
        counts[(start.weekday() + i) % 7] += total // 7 + (1 if i < total % 7 else 0)
    return counts


class AnalyticsService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _scope(
        self, s: AsyncSession, ctx: RequestContext, branch_id: uuid.UUID | None
    ) -> list[Branch]:
        q = select(Branch).where(Branch.gym_id == ctx.tenant_id, Branch.status == "active")
        if ctx.branch_scope is not None:
            q = q.where(Branch.id.in_(ctx.branch_scope))
        if branch_id is not None:
            q = q.where(Branch.id == branch_id)
        branches = list(await s.scalars(q))
        if branch_id is not None and not branches:
            raise NotFoundError("Branch not found")
        return branches

    async def peak_hours(
        self, ctx: RequestContext, days: int, branch_id: uuid.UUID | None
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            settings = load_settings(gym.settings)
            today = local_today(gym.timezone)
            end = today - timedelta(days=1)
            start = end - timedelta(days=days - 1)
            branches = await self._scope(s, ctx, branch_id)
            ids = [b.id for b in branches]
            known, open_grid = _open_grid([b.opening_hours or {} for b in branches])

            h_scope = and_(
                AttendanceHourlyStat.gym_id == ctx.tenant_id,
                AttendanceHourlyStat.branch_id.in_(ids),
            )
            d_scope = and_(
                AttendanceDailyStat.gym_id == ctx.tenant_id, AttendanceDailyStat.branch_id.in_(ids)
            )
            first = await s.scalar(select(func.min(AttendanceDailyStat.local_date)).where(d_scope))
            eff_start = max(start, first) if first else end + timedelta(days=1)
            observed = max((end - eff_start).days + 1, 0)
            per_weekday = _weekday_counts(eff_start, end)

            sums: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
            today_hours: dict[int, list[int]] = defaultdict(lambda: [0, 0])
            for d, h, ci, pr in (
                (
                    await s.execute(
                        select(
                            AttendanceHourlyStat.local_date,
                            AttendanceHourlyStat.hour,
                            func.sum(AttendanceHourlyStat.check_ins),
                            func.sum(AttendanceHourlyStat.present_est),
                        )
                        .where(
                            h_scope,
                            AttendanceHourlyStat.local_date >= eff_start,
                            AttendanceHourlyStat.local_date <= today,
                        )
                        .group_by(AttendanceHourlyStat.local_date, AttendanceHourlyStat.hour)
                    )
                )
                .tuples()
                .all()
            ):
                if d == today:
                    today_hours[int(h)] = [int(ci or 0), int(pr or 0)]
                else:
                    cell = sums[(d.weekday(), int(h))]
                    cell[0] += int(ci or 0)
                    cell[1] += int(pr or 0)

            daily_rows = {
                d: (int(ci or 0), int(vc or 0), int(mm or 0))
                for d, ci, vc, mm in (
                    await s.execute(
                        select(
                            AttendanceDailyStat.local_date,
                            func.sum(AttendanceDailyStat.check_ins),
                            func.sum(AttendanceDailyStat.visits_with_checkout),
                            func.sum(AttendanceDailyStat.measured_minutes),
                        )
                        .where(
                            d_scope,
                            AttendanceDailyStat.local_date >= start,
                            AttendanceDailyStat.local_date <= end,
                        )
                        .group_by(AttendanceDailyStat.local_date)
                    )
                )
                .tuples()
                .all()
            }
            # Distinct members can't be summed across branches/days: count them from the source.
            rec = and_(
                AttendanceRecord.gym_id == ctx.tenant_id,
                AttendanceRecord.branch_id.in_(ids),
                AttendanceRecord.voided_at.is_(None),
                AttendanceRecord.local_date >= start,
                AttendanceRecord.local_date <= end,
            )
            unique_by_day = dict(
                (
                    await s.execute(
                        select(
                            AttendanceRecord.local_date,
                            func.count(func.distinct(AttendanceRecord.member_id)),
                        )
                        .where(rec)
                        .group_by(AttendanceRecord.local_date)
                    )
                )
                .tuples()
                .all()
            )
            unique_total = int(
                await s.scalar(
                    select(func.count(func.distinct(AttendanceRecord.member_id))).where(rec)
                )
                or 0
            )
            computed_at = await s.scalar(
                select(func.max(AttendanceDailyStat.computed_at)).where(
                    d_scope, AttendanceDailyStat.local_date >= start
                )
            )

        def avg(total: int, n: int) -> float:
            return round(total / n, 2) if n else 0.0

        heatmap = []
        for wd in range(7):
            for h in range(24):
                ci, pr = sums.get((wd, h), [0, 0])
                heatmap.append(
                    {
                        "weekday": wd,
                        "hour": h,
                        "avg_check_ins": avg(ci, per_weekday[wd]),
                        "avg_present": avg(pr, per_weekday[wd]),
                        "open": open_grid[wd][h] if known else ci > 0,
                    }
                )
        by_hour = []
        for h in range(24):
            ci = sum(sums.get((wd, h), [0, 0])[0] for wd in range(7))
            pr = sum(sums.get((wd, h), [0, 0])[1] for wd in range(7))
            by_hour.append(
                {"hour": h, "avg_check_ins": avg(ci, observed), "avg_present": avg(pr, observed)}
            )
        by_weekday = [
            {
                "weekday": wd,
                "days": per_weekday[wd],
                "avg_check_ins": avg(
                    sum(sums.get((wd, h), [0, 0])[0] for h in range(24)), per_weekday[wd]
                ),
            }
            for wd in range(7)
        ]
        daily = []
        d = start
        while d <= end:
            daily.append(
                {
                    "date": d,
                    "check_ins": daily_rows.get(d, (0, 0, 0))[0],
                    "unique_members": int(unique_by_day.get(d, 0)),
                }
            )
            d += timedelta(days=1)

        check_ins = sum(v[0] for v in daily_rows.values())
        with_checkout = sum(v[1] for v in daily_rows.values())
        minutes = sum(v[2] for v in daily_rows.values())
        share = round(with_checkout / check_ins, 3) if check_ins else 0.0
        method = "measured" if share >= 0.95 else "mixed" if share >= 0.05 else "assumed"
        days_with_visits = sum(1 for v in daily_rows.values() if v[0] > 0)
        sufficient = observed >= MIN_DAYS and check_ins > 0

        slots = [c for c in heatmap if c["open"] and c["avg_present"] > 0]
        busiest = sorted(slots, key=lambda c: (-c["avg_present"], c["weekday"], c["hour"]))[:3]
        quiet_pool = [c for c in heatmap if c["open"]] if known else slots
        quietest = sorted(quiet_pool, key=lambda c: (c["avg_present"], c["weekday"], c["hour"]))[:3]
        usual_today = {
            c["hour"]: c["avg_present"] for c in heatmap if c["weekday"] == today.weekday()
        }

        notes = [
            "Check-ins are counted from device punches and front-desk check-ins; voided "
            "check-ins are excluded.",
        ]
        if method == "measured":
            notes.append("“In the gym” uses recorded entry and exit times.")
        elif method == "mixed":
            notes.append(
                "“In the gym” is an estimate: visits without an exit punch are assumed to last "
                f"{settings.attendance_assumed_visit_minutes} minutes."
            )
        else:
            minutes_note = settings.attendance_assumed_visit_minutes
            notes.append(
                "“In the gym” is an estimate, not live occupancy: devices here record entry "
                f"only, so each visit is assumed to last {minutes_note} minutes."
            )
        if first and first > start:
            notes.append(f"Averages start at the first recorded visit ({first:%d %b %Y}).")
        if not sufficient:
            notes.append(
                f"Fewer than {MIN_DAYS} days of check-ins in this range, so patterns may not be "
                "reliable yet."
            )

        return {
            "timezone": gym.timezone,
            "branch_id": branch_id,
            "start": start,
            "end": end,
            "days": days,
            "days_observed": observed,
            "days_with_visits": days_with_visits,
            "sufficient": sufficient,
            "computed_at": computed_at,
            "check_ins": check_ins,
            "unique_members": unique_total,
            "avg_daily_check_ins": avg(check_ins, observed),
            "opening_hours_known": known,
            "estimate": {
                "method": method,
                "assumed_visit_minutes": settings.attendance_assumed_visit_minutes,
                "measured_share": share,
                "avg_measured_minutes": round(minutes / with_checkout) if with_checkout else None,
            },
            "heatmap": heatmap,
            "by_hour": by_hour,
            "by_weekday": by_weekday,
            "daily": daily,
            "busiest": busiest if sufficient else [],
            "quietest": quietest if sufficient else [],
            "today": [
                {
                    "hour": h,
                    "check_ins": today_hours.get(h, [0, 0])[0],
                    "present": today_hours.get(h, [0, 0])[1],
                    "usual_present": usual_today.get(h, 0.0),
                }
                for h in range(24)
            ],
            "today_date": today,
            "notes": notes,
        }

    async def crowd(self, ctx: RequestContext) -> dict[str, Any]:
        """Member-facing: usual crowd levels for the member's branch, never member-level data.
        Levels are relative to the branch's own busiest usual hour; raw counts aren't shown."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            tz = ZoneInfo(gym.timezone)
            now_local = utcnow().astimezone(tz)
            today = now_local.date()
            member = await s.scalar(
                select(Member).where(
                    Member.gym_id == ctx.tenant_id,
                    Member.gym_user_id == ctx.gym_user_id,
                    Member.deleted_at.is_(None),
                )
            )
            if member is None:
                raise NotFoundError("Your member record wasn't found. Contact the gym.")
            branches = list(
                await s.scalars(
                    select(Branch).where(Branch.gym_id == ctx.tenant_id, Branch.status == "active")
                )
            )
            branch = next((b for b in branches if b.id == member.home_branch_id), None)
            if branch is None and len(branches) == 1:
                branch = branches[0]
            base: dict[str, Any] = {
                "available": False,
                "reason": None,
                "branch_name": branch.name if branch else None,
                "weekday": today.weekday(),
                "now_hour": now_local.hour,
                "now_level": None,
                "now_label": None,
                "live_level": None,
                "live_label": None,
                "hours": [],
                "quiet_times_today": [],
                "basis": "Usual levels from check-ins over the last 8 weeks. Not live occupancy.",
            }
            if branch is None:
                base["reason"] = "Ask the gym to set your home branch to see crowd times."
                return base
            end = today - timedelta(days=1)
            start = end - timedelta(days=MEMBER_WINDOW - 1)
            first = await s.scalar(
                select(func.min(AttendanceDailyStat.local_date)).where(
                    AttendanceDailyStat.gym_id == ctx.tenant_id,
                    AttendanceDailyStat.branch_id == branch.id,
                )
            )
            eff_start = max(start, first) if first else today
            observed = max((end - eff_start).days + 1, 0)
            per_weekday = _weekday_counts(eff_start, end)
            sums: dict[tuple[int, int], int] = defaultdict(int)
            total = 0
            for d, h, ci, pr in (
                (
                    await s.execute(
                        select(
                            AttendanceHourlyStat.local_date,
                            AttendanceHourlyStat.hour,
                            AttendanceHourlyStat.check_ins,
                            AttendanceHourlyStat.present_est,
                        ).where(
                            AttendanceHourlyStat.gym_id == ctx.tenant_id,
                            AttendanceHourlyStat.branch_id == branch.id,
                            AttendanceHourlyStat.local_date >= eff_start,
                            AttendanceHourlyStat.local_date <= end,
                        )
                    )
                )
                .tuples()
                .all()
            ):
                sums[(d.weekday(), int(h))] += int(pr)
                total += int(ci)
            if observed < MIN_MEMBER_DAYS or total < MIN_MEMBER_CHECK_INS:
                base["reason"] = (
                    "Not enough check-in history yet. Crowd times appear after a few weeks."
                )
                return base

            avgs = {k: v / per_weekday[k[0]] for k, v in sums.items() if per_weekday[k[0]] > 0}
            peak = max(avgs.values(), default=0.0)
            if peak <= 0:
                base["reason"] = "Not enough check-in history yet."
                return base
            known, grid = _open_grid([branch.opening_hours or {}])
            wd = today.weekday()
            hours: list[dict[str, Any]] = []
            for h in range(24):
                rel = round(avgs.get((wd, h), 0.0) / peak, 3)
                is_open = grid[wd][h] if known else rel > 0
                hours.append({"hour": h, "level": _level(rel), "relative": rel, "open": is_open})
            now = hours[now_local.hour]
            base.update(
                available=True,
                hours=hours,
                now_level=now["level"] if now["open"] else None,
                now_label=f"Usually {now['level']} at this time" if now["open"] else None,
                quiet_times_today=[
                    x["hour"]
                    for x in hours
                    if x["hour"] > now_local.hour and x["open"] and x["level"] == "quiet"
                ][:3],
            )

            modes = list(
                await s.scalars(
                    select(BiometricDevice.direction_mode).where(
                        BiometricDevice.gym_id == ctx.tenant_id,
                        BiometricDevice.branch_id == branch.id,
                        BiometricDevice.status == "active",
                    )
                )
            )
            if modes and all(m == "in_out" for m in modes):
                present = int(
                    await s.scalar(
                        select(func.count()).where(
                            AttendanceRecord.gym_id == ctx.tenant_id,
                            AttendanceRecord.branch_id == branch.id,
                            AttendanceRecord.voided_at.is_(None),
                            AttendanceRecord.check_out_at.is_(None),
                            AttendanceRecord.check_in_at >= utcnow() - LIVE_WINDOW,
                        )
                    )
                    or 0
                )
                live = _level(min(present / peak, 1.0))
                base["live_level"] = live
                base["live_label"] = f"Live: {live} now (from entry and exit punches)"
            return base
