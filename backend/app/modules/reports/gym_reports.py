"""Gym report definitions (Phase 16, ADR-040). Each query reads the ledger/source tables inside
one tenant transaction, honours the caller's branch scope (members of other branches are
invisible, as everywhere else) and works in the gym's local dates."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import utcnow
from app.core.dates import local_day_bounds
from app.core.resources import Resources
from app.modules.auth.models import User
from app.modules.members.models import Member
from app.modules.memberships.models import LIVE_STATES, MemberSubscription, SubscriptionState
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.reports.registry import (
    MAX_ROWS,
    Column,
    ColumnKind,
    Filter,
    ParsedParams,
    ReportDef,
    ReportResult,
    RunScope,
    SummaryItem,
    register,
)
from app.modules.tenants.models import Branch, Gym, GymUser

# --- shared helpers -----------------------------------------------------------------------------

RANGE = Filter("range", "Dates", "date_range")
RANGE_OPTIONAL = Filter("range", "Joined between", "date_range", default_days=None)
BRANCH = Filter("branch_id", "Branch", "branch")
METHODS = (
    ("cash", "Cash"),
    ("upi", "UPI"),
    ("card", "Card"),
    ("bank_transfer", "Bank transfer"),
    ("other", "Other"),
)
METHOD_TEXT = dict(METHODS)


def _member_visible(scope: RunScope) -> ColumnElement[bool]:
    if scope.branch_scope is None:
        return Member.id.is_not(None)
    return or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(scope.branch_scope))


def _member_filters(scope: RunScope, p: ParsedParams) -> list[ColumnElement[bool]]:
    conds = [Member.gym_id == scope.gym_id, Member.deleted_at.is_(None), _member_visible(scope)]
    branch = p.uuid("branch_id")
    if branch is not None:
        conds.append(Member.home_branch_id == branch)
    return conds


async def _gym(s: AsyncSession, scope: RunScope) -> Gym:
    assert scope.gym_id is not None
    return await s.get_one(Gym, scope.gym_id)


def _bounds(gym: Gym, p: ParsedParams) -> tuple[datetime, datetime]:
    assert p.start is not None and p.end is not None
    lo, _ = local_day_bounds(p.start, gym.timezone)
    _, hi = local_day_bounds(p.end, gym.timezone)
    return lo, hi


def _cap(rows: list[dict[str, Any]], result: ReportResult) -> ReportResult:
    if len(rows) > MAX_ROWS:
        result.rows, result.truncated = rows[:MAX_ROWS], True
        result.notes.append(f"Only the first {MAX_ROWS:,} rows are included. Narrow the filters.")
    else:
        result.rows = rows
    return result


async def _user_names(s: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return dict(
        (await s.execute(select(User.id, User.full_name).where(User.id.in_(wanted)))).tuples().all()
    )


async def _branch_names(s: AsyncSession, gym_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(
        (await s.execute(select(Branch.id, Branch.name).where(Branch.gym_id == gym_id)))
        .tuples()
        .all()
    )


def _pct(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def _paid_subquery(gym_id: uuid.UUID) -> Any:
    """Recorded payments allocated to the outer ``MemberSubscription`` row."""
    return (
        select(func.coalesce(func.sum(PaymentAllocation.amount_minor), 0))
        .join(Payment, and_(Payment.id == PaymentAllocation.payment_id, Payment.gym_id == gym_id))
        .where(
            PaymentAllocation.gym_id == gym_id,
            PaymentAllocation.subscription_id == MemberSubscription.id,
            Payment.status == "recorded",
        )
        .scalar_subquery()
    )


# --- revenue ------------------------------------------------------------------------------------


async def payment_register(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        conds: list[ColumnElement[bool]] = [
            Payment.gym_id == gym.id,
            Payment.paid_at >= lo,
            Payment.paid_at < hi,
            _member_visible(scope),
        ]
        if (m := p.get("method")) is not None:
            conds.append(Payment.method == m)
        if (st := p.get("status")) is not None:
            conds.append(Payment.status == st)
        if (b := p.uuid("branch_id")) is not None:
            conds.append(Payment.branch_id == b)
        rows = list(
            (
                await s.execute(
                    select(Payment, Member)
                    .join(Member, and_(Member.id == Payment.member_id, Member.gym_id == gym.id))
                    .where(*conds)
                    .order_by(Payment.paid_at.desc())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        names = await _user_names(s, {pay.recorded_by for pay, _ in rows})
        branches = await _branch_names(s, gym.id)
    out: list[dict[str, Any]] = [
        {
            "paid_at": pay.paid_at,
            "receipt_no": pay.receipt_no,
            "member": m.full_name,
            "member_code": m.member_code,
            "branch": branches.get(pay.branch_id) if pay.branch_id else None,
            "method": METHOD_TEXT.get(pay.method, pay.method),
            "amount": pay.amount_minor,
            "status": "voided" if pay.status != "recorded" else "recorded",
            "reference": pay.reference,
            "recorded_by": names.get(pay.recorded_by) if pay.recorded_by else None,
        }
        for pay, m in rows
    ]
    ok = [r for r in out if r["status"] == "recorded"]
    collected = sum(r["amount"] for r in ok)
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [
        SummaryItem("Collected", collected, "money"),
        SummaryItem("Payments", len(ok)),
        SummaryItem("Average payment", collected // len(ok) if ok else 0, "money"),
        SummaryItem("Voided", sum(r["amount"] for r in out if r["status"] != "recorded"), "money"),
    ]
    by_method: dict[str, int] = defaultdict(int)
    for r in ok:
        by_method[r["method"]] += r["amount"]
    result.summary += [
        SummaryItem(f"By {k}", v, "money")
        for k, v in sorted(by_method.items(), key=lambda x: -x[1])
    ]
    return _cap(out, result)


async def revenue_by_plan(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        mconds = _member_filters(scope, p)
        sold = (
            (
                await s.execute(
                    select(
                        MemberSubscription.plan_name,
                        func.count(),
                        func.count().filter(MemberSubscription.renewed_from_id.is_not(None)),
                        func.coalesce(func.sum(MemberSubscription.amount_due_minor), 0),
                        func.coalesce(func.sum(MemberSubscription.discount_minor), 0),
                    )
                    .join(
                        Member,
                        and_(Member.id == MemberSubscription.member_id, Member.gym_id == gym.id),
                    )
                    .where(
                        MemberSubscription.gym_id == gym.id,
                        MemberSubscription.created_at >= lo,
                        MemberSubscription.created_at < hi,
                        MemberSubscription.status != SubscriptionState.CANCELLED,
                        *mconds,
                    )
                    .group_by(MemberSubscription.plan_name)
                )
            )
            .tuples()
            .all()
        )
        collected = dict(
            (
                await s.execute(
                    select(MemberSubscription.plan_name, func.sum(PaymentAllocation.amount_minor))
                    .join(
                        Payment,
                        and_(Payment.id == PaymentAllocation.payment_id, Payment.gym_id == gym.id),
                    )
                    .join(
                        MemberSubscription,
                        and_(
                            MemberSubscription.id == PaymentAllocation.subscription_id,
                            MemberSubscription.gym_id == gym.id,
                        ),
                    )
                    .join(Member, and_(Member.id == Payment.member_id, Member.gym_id == gym.id))
                    .where(
                        PaymentAllocation.gym_id == gym.id,
                        Payment.status == "recorded",
                        Payment.paid_at >= lo,
                        Payment.paid_at < hi,
                        *mconds,
                    )
                    .group_by(MemberSubscription.plan_name)
                )
            )
            .tuples()
            .all()
        )
    plans: dict[str, dict[str, Any]] = {}
    for name, count, renewals, booked, discounts in sold:
        plans[name] = {
            "plan": name,
            "sold": int(count),
            "new": int(count) - int(renewals),
            "renewals": int(renewals),
            "booked": int(booked),
            "discounts": int(discounts),
            "collected": 0,
        }
    for name, amount in collected.items():
        row = plans.setdefault(
            name,
            {
                "plan": name,
                "sold": 0,
                "new": 0,
                "renewals": 0,
                "booked": 0,
                "discounts": 0,
                "collected": 0,
            },
        )
        row["collected"] = int(amount or 0)
    rows = sorted(plans.values(), key=lambda r: -r["booked"])
    total_collected = sum(r["collected"] for r in rows)
    for r in rows:
        r["share"] = _pct(r["collected"], total_collected)
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Memberships sold", sum(r["sold"] for r in rows)),
        SummaryItem("Booked", sum(r["booked"] for r in rows), "money"),
        SummaryItem("Discounts given", sum(r["discounts"] for r in rows), "money"),
        SummaryItem("Collected in period", total_collected, "money"),
    ]
    result.notes.append(
        "Booked counts memberships sold in the period; collected counts payments received in "
        "the period, whenever the membership was sold."
    )
    return result


async def outstanding_dues(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        paid = _paid_subquery(gym.id)
        terms = (
            (
                await s.execute(
                    select(
                        Member,
                        MemberSubscription.plan_name,
                        MemberSubscription.end_date,
                        MemberSubscription.amount_due_minor,
                        paid,
                    )
                    .join(
                        Member,
                        and_(Member.id == MemberSubscription.member_id, Member.gym_id == gym.id),
                    )
                    .where(
                        MemberSubscription.gym_id == gym.id,
                        MemberSubscription.status.in_([*LIVE_STATES, SubscriptionState.EXPIRED]),
                        MemberSubscription.amount_due_minor > paid,
                        *_member_filters(scope, p),
                    )
                )
            )
            .tuples()
            .all()
        )
        branches = await _branch_names(s, gym.id)
    by_member: dict[uuid.UUID, dict[str, Any]] = {}
    for m, plan, end, due, got in terms:
        row = by_member.setdefault(
            m.id,
            {
                "member": m.full_name,
                "member_code": m.member_code,
                "phone": m.phone,
                "branch": branches.get(m.home_branch_id) if m.home_branch_id else None,
                "status": m.status,
                "plans": [],
                "terms": 0,
                "due": 0,
                "paid": 0,
                "oldest_end": end,
            },
        )
        row["plans"].append(plan)
        row["terms"] += 1
        row["due"] += int(due)
        row["paid"] += int(got)
        row["oldest_end"] = min(row["oldest_end"], end)
    rows: list[dict[str, Any]] = []
    for row in by_member.values():
        row["plans"] = ", ".join(dict.fromkeys(row["plans"]))
        row["balance"] = row["due"] - row["paid"]
        row["days_overdue"] = max(0, (scope.today - row["oldest_end"]).days)
        rows.append(row)
    rows.sort(key=lambda r: -r["balance"])
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [
        SummaryItem("Outstanding", sum(r["balance"] for r in rows), "money"),
        SummaryItem("Members owing", len(rows)),
        SummaryItem(
            "Owed by expired members",
            sum(r["balance"] for r in rows if r["status"] == "expired"),
            "money",
        ),
    ]
    return _cap(rows, result)


# --- memberships ------------------------------------------------------------------------------


async def membership_sales(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        conds = [
            MemberSubscription.gym_id == gym.id,
            MemberSubscription.created_at >= lo,
            MemberSubscription.created_at < hi,
            *_member_filters(scope, p),
        ]
        if (plan := p.uuid("plan_id")) is not None:
            conds.append(MemberSubscription.plan_id == plan)
        kind = p.get("kind")
        if kind == "new":
            conds.append(MemberSubscription.renewed_from_id.is_(None))
        elif kind == "renewal":
            conds.append(MemberSubscription.renewed_from_id.is_not(None))
        paid = _paid_subquery(gym.id)
        rows_db = (
            (
                await s.execute(
                    select(MemberSubscription, Member, paid)
                    .join(
                        Member,
                        and_(Member.id == MemberSubscription.member_id, Member.gym_id == gym.id),
                    )
                    .where(*conds)
                    .order_by(MemberSubscription.created_at.desc())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        rows: list[dict[str, Any]] = []
        for t, m, got in rows_db:
            cancelled = t.status == SubscriptionState.CANCELLED
            rows.append(
                {
                    "sold_at": t.created_at,
                    "member": m.full_name,
                    "member_code": m.member_code,
                    "plan": t.plan_name,
                    "kind": "Renewal" if t.renewed_from_id else "New",
                    "start_date": t.start_date,
                    "end_date": t.end_date,
                    "price": t.price_minor + t.registration_fee_minor,
                    "discount": t.discount_minor,
                    "due": t.amount_due_minor,
                    "paid": int(got),
                    "balance": 0 if cancelled else max(0, t.amount_due_minor - int(got)),
                    "status": t.status,
                }
            )
    live = [r for r in rows if r["status"] != SubscriptionState.CANCELLED]
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [
        SummaryItem("Sold", len(live)),
        SummaryItem("New", sum(1 for r in live if r["kind"] == "New")),
        SummaryItem("Renewals", sum(1 for r in live if r["kind"] == "Renewal")),
        SummaryItem("Booked", sum(r["due"] for r in live), "money"),
        SummaryItem("Discounts", sum(r["discount"] for r in live), "money"),
        SummaryItem("Still owed", sum(r["balance"] for r in live), "money"),
        SummaryItem("Cancelled", len(rows) - len(live)),
    ]
    return _cap(rows, result)


async def expiring_memberships(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    window = p.int("within", 30)
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        later = aliased(MemberSubscription)
        paid = _paid_subquery(gym.id)
        include_lapsed = p.get("include_lapsed") == "yes"
        start = scope.today - timedelta(days=30) if include_lapsed else scope.today
        rows_db = (
            (
                await s.execute(
                    select(MemberSubscription, Member, paid)
                    .join(
                        Member,
                        and_(Member.id == MemberSubscription.member_id, Member.gym_id == gym.id),
                    )
                    .where(
                        MemberSubscription.gym_id == gym.id,
                        MemberSubscription.status.in_(
                            [
                                SubscriptionState.ACTIVE,
                                SubscriptionState.FROZEN,
                                SubscriptionState.GRACE,
                                SubscriptionState.EXPIRED,
                            ]
                        ),
                        MemberSubscription.end_date >= start,
                        MemberSubscription.end_date <= scope.today + timedelta(days=window),
                        ~select(later.id)
                        .where(
                            later.gym_id == gym.id,
                            later.member_id == MemberSubscription.member_id,
                            later.start_date > MemberSubscription.end_date,
                            later.status.in_(LIVE_STATES),
                        )
                        .exists(),
                        *_member_filters(scope, p),
                    )
                    .order_by(MemberSubscription.end_date)
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        branches = await _branch_names(s, gym.id)
        rows = [
            {
                "member": m.full_name,
                "member_code": m.member_code,
                "phone": m.phone,
                "branch": branches.get(m.home_branch_id) if m.home_branch_id else None,
                "plan": t.plan_name,
                "end_date": t.end_date,
                "days_left": (t.end_date - scope.today).days,
                "balance": max(0, t.amount_due_minor - int(got)),
                "status": t.status,
            }
            for t, m, got in rows_db
        ]
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [
        SummaryItem("Ending in the window", sum(1 for r in rows if r["days_left"] >= 0)),
        SummaryItem("Ending in 7 days", sum(1 for r in rows if 0 <= r["days_left"] <= 7)),
        SummaryItem("Already ended", sum(1 for r in rows if r["days_left"] < 0)),
        SummaryItem("Unpaid on these", sum(r["balance"] for r in rows), "money"),
    ]
    result.notes.append("Members who already have a later membership booked are left out.")
    return _cap(rows, result)


async def renewal_rate(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    assert p.start is not None and p.end is not None
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        later = aliased(MemberSubscription)
        renewed = (
            select(later.id)
            .where(
                later.gym_id == gym.id,
                later.member_id == MemberSubscription.member_id,
                later.start_date > MemberSubscription.start_date,
                later.status != SubscriptionState.CANCELLED,
            )
            .exists()
        )
        conds = [
            MemberSubscription.gym_id == gym.id,
            MemberSubscription.end_date >= p.start,
            MemberSubscription.end_date <= min(p.end, scope.today),
            MemberSubscription.status != SubscriptionState.CANCELLED,
            *_member_filters(scope, p),
        ]
        if (plan := p.uuid("plan_id")) is not None:
            conds.append(MemberSubscription.plan_id == plan)
        stats = (
            (
                await s.execute(
                    select(
                        MemberSubscription.plan_name,
                        func.count(),
                        func.count().filter(renewed),
                    )
                    .join(
                        Member,
                        and_(Member.id == MemberSubscription.member_id, Member.gym_id == gym.id),
                    )
                    .where(*conds)
                    .group_by(MemberSubscription.plan_name)
                )
            )
            .tuples()
            .all()
        )
    rows: list[dict[str, Any]] = []
    for plan_name, ended, ren in stats:
        rows.append(
            {
                "plan": plan_name,
                "ended": int(ended),
                "renewed": int(ren),
                "lapsed": int(ended) - int(ren),
                "renewal_rate": _pct(int(ren), int(ended)),
            }
        )
    rows.sort(key=lambda r: -r["ended"])
    ended_all = sum(r["ended"] for r in rows)
    renewed_all = sum(r["renewed"] for r in rows)
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Memberships ended", ended_all),
        SummaryItem("Renewed", renewed_all),
        SummaryItem("Lapsed", ended_all - renewed_all),
        SummaryItem("Renewal rate", _pct(renewed_all, ended_all), "percent"),
    ]
    result.notes.append(
        "A membership counts as renewed when the same member has any later membership "
        "(before or after it ended). Dates after today are ignored."
    )
    return result


# --- members ------------------------------------------------------------------------------------


async def member_register(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        conds = _member_filters(scope, p)
        if (st := p.get("status")) is not None:
            conds.append(Member.status == st)
        if p.start is not None and p.end is not None:
            conds += [Member.joined_on >= p.start, Member.joined_on <= p.end]
        current = aliased(MemberSubscription)
        cur = (
            select(current.plan_name, current.end_date)
            .where(
                current.gym_id == gym.id,
                current.member_id == Member.id,
                current.status.in_(
                    [
                        SubscriptionState.ACTIVE,
                        SubscriptionState.FROZEN,
                        SubscriptionState.GRACE,
                        SubscriptionState.EXPIRED,
                    ]
                ),
            )
            .order_by(current.end_date.desc())
            .limit(1)
            .lateral()
        )
        rows_db = (
            (
                await s.execute(
                    select(Member, cur.c.plan_name, cur.c.end_date, GymUser.status)
                    .select_from(Member)  # explicit left side next to the LATERAL subquery
                    .outerjoin(cur, func.true())
                    .outerjoin(
                        GymUser, and_(GymUser.id == Member.gym_user_id, GymUser.gym_id == gym.id)
                    )
                    .where(*conds)
                    .order_by(Member.joined_on.desc(), Member.member_code)
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        branches = await _branch_names(s, gym.id)
        rows = [
            {
                "member_code": m.member_code,
                "member": m.full_name,
                "phone": m.phone,
                "email": m.email,
                "status": m.status,
                "joined_on": m.joined_on,
                "branch": branches.get(m.home_branch_id) if m.home_branch_id else None,
                "plan": plan,
                "plan_end": end,
                "app_access": "Yes" if gu_status == "active" else "No",
            }
            for m, plan, end, gu_status in rows_db
        ]
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[r["status"]] += 1
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [SummaryItem("Members", len(rows))] + [
        SummaryItem(k.capitalize() if k != "none" else "No membership", v)
        for k, v in sorted(counts.items(), key=lambda x: -x[1])
    ]
    return _cap(rows, result)


async def inactive_members(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    from app.modules.attendance.models import AttendanceRecord

    days = p.int("days", 14)
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        last = (
            select(
                AttendanceRecord.member_id,
                func.max(AttendanceRecord.local_date).label("last_visit"),
            )
            .where(AttendanceRecord.gym_id == gym.id, AttendanceRecord.voided_at.is_(None))
            .group_by(AttendanceRecord.member_id)
            .subquery()
        )
        cutoff = scope.today - timedelta(days=days)
        rows_db = (
            (
                await s.execute(
                    select(Member, last.c.last_visit)
                    .outerjoin(last, last.c.member_id == Member.id)
                    .where(
                        *_member_filters(scope, p),
                        Member.status.in_(["active", "grace"]),
                        or_(last.c.last_visit.is_(None), last.c.last_visit < cutoff),
                        Member.joined_on < cutoff,
                    )
                    .order_by(last.c.last_visit.asc().nulls_first())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        branches = await _branch_names(s, gym.id)
        rows = [
            {
                "member": m.full_name,
                "member_code": m.member_code,
                "phone": m.phone,
                "branch": branches.get(m.home_branch_id) if m.home_branch_id else None,
                "status": m.status,
                "last_visit": lv,
                "days_since": (scope.today - lv).days if lv else None,
            }
            for m, lv in rows_db
        ]
    result = ReportResult(rows=[], currency=gym.currency)
    result.summary = [
        SummaryItem(f"No visit in {days}+ days", len(rows)),
        SummaryItem("Never visited", sum(1 for r in rows if r["last_visit"] is None)),
    ]
    result.notes.append(
        "Members with an active or grace membership who joined before the window. Visits come "
        "from check-ins (device or manual)."
    )
    return _cap(rows, result)


# --- attendance ---------------------------------------------------------------------------------


async def attendance_daily(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    from app.modules.attendance.models import AttendanceRecord

    assert p.start is not None and p.end is not None
    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        conds: list[ColumnElement[bool]] = [
            AttendanceRecord.gym_id == gym.id,
            AttendanceRecord.voided_at.is_(None),
            AttendanceRecord.local_date >= p.start,
            AttendanceRecord.local_date <= p.end,
        ]
        if scope.branch_scope is not None:
            conds.append(AttendanceRecord.branch_id.in_(scope.branch_scope))
        if (b := p.uuid("branch_id")) is not None:
            conds.append(AttendanceRecord.branch_id == b)
        minutes = (
            func.extract("epoch", AttendanceRecord.check_out_at - AttendanceRecord.check_in_at) / 60
        )
        per_day = {
            d: (int(v), int(u), int(dev), int(man), float(avg) if avg is not None else None)
            for d, v, u, dev, man, avg in (
                await s.execute(
                    select(
                        AttendanceRecord.local_date,
                        func.count(),
                        func.count(func.distinct(AttendanceRecord.member_id)),
                        func.count().filter(AttendanceRecord.source == "device"),
                        func.count().filter(AttendanceRecord.source == "manual"),
                        func.avg(minutes).filter(
                            AttendanceRecord.check_out_at.is_not(None), minutes <= 600
                        ),
                    )
                    .where(*conds)
                    .group_by(AttendanceRecord.local_date)
                )
            )
            .tuples()
            .all()
        }
        unique = int(
            await s.scalar(
                select(func.count(func.distinct(AttendanceRecord.member_id))).where(*conds)
            )
            or 0
        )
    rows: list[dict[str, Any]] = []
    cursor: date = p.start
    while cursor <= p.end:
        v, u, dev, man, avg = per_day.get(cursor, (0, 0, 0, 0, None))
        rows.append(
            {
                "date": cursor,
                "weekday": cursor.strftime("%a"),
                "visits": v,
                "members": u,
                "device": dev,
                "manual": man,
                "avg_minutes": round(avg) if avg is not None else None,
            }
        )
        cursor += timedelta(days=1)
    total = sum(r["visits"] for r in rows)
    busiest = max(rows, key=lambda r: r["visits"]) if rows else None
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Visits", total),
        SummaryItem("Members who visited", unique),
        SummaryItem("Average per day", round(total / len(rows), 1) if rows else 0),
    ]
    if busiest and busiest["visits"]:
        result.summary.append(
            SummaryItem("Busiest day", f"{busiest['date']:%d %b} ({busiest['visits']})", "text")
        )
    return result


# --- trainers -----------------------------------------------------------------------------------


async def trainer_activity(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    from app.modules.nutrition.models import NutritionAssignment
    from app.modules.trainers.models import TrainerAssignment, TrainerSession
    from app.modules.workouts.models import WorkoutAssignment

    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        trainers = list(
            (
                await s.execute(
                    select(GymUser.id, GymUser.user_id, User.full_name, GymUser.status)
                    .join(User, User.id == GymUser.user_id)
                    .where(GymUser.gym_id == gym.id, GymUser.kind == "trainer")
                )
            )
            .tuples()
            .all()
        )
        assigned = dict(
            (
                await s.execute(
                    select(TrainerAssignment.trainer_gym_user_id, func.count())
                    .where(
                        TrainerAssignment.gym_id == gym.id,
                        or_(
                            TrainerAssignment.ends_on.is_(None),
                            TrainerAssignment.ends_on >= scope.today,
                        ),
                    )
                    .group_by(TrainerAssignment.trainer_gym_user_id)
                )
            )
            .tuples()
            .all()
        )
        sessions: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for gu, st, n in (
            (
                await s.execute(
                    select(TrainerSession.trainer_gym_user_id, TrainerSession.status, func.count())
                    .where(
                        TrainerSession.gym_id == gym.id,
                        TrainerSession.starts_at >= lo,
                        TrainerSession.starts_at < hi,
                    )
                    .group_by(TrainerSession.trainer_gym_user_id, TrainerSession.status)
                )
            )
            .tuples()
            .all()
        ):
            sessions[gu][st] = int(n)

        async def by_user(model: Any) -> dict[uuid.UUID, int]:
            return {
                k: int(v)
                for k, v in (
                    await s.execute(
                        select(model.assigned_by, func.count())
                        .where(
                            model.gym_id == gym.id, model.created_at >= lo, model.created_at < hi
                        )
                        .group_by(model.assigned_by)
                    )
                )
                .tuples()
                .all()
                if k is not None
            }

        workouts = await by_user(WorkoutAssignment)
        meals = await by_user(NutritionAssignment)
    rows: list[dict[str, Any]] = []
    for gu_id, user_id, name, status in trainers:
        ss = sessions.get(gu_id, {})
        done, noshow = ss.get("completed", 0), ss.get("no_show", 0)
        row = {
            "trainer": name,
            "status": status,
            "members": int(assigned.get(gu_id, 0)),
            "sessions": sum(ss.values()),
            "completed": done,
            "no_show": noshow,
            "cancelled": ss.get("cancelled", 0),
            "completion_rate": _pct(done, done + noshow),
            "workout_plans": workouts.get(user_id, 0),
            "meal_plans": meals.get(user_id, 0),
        }
        if status == "active" or row["sessions"] or row["members"]:
            rows.append(row)
    rows.sort(key=lambda r: (-r["completed"], -r["members"]))
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Trainers", len(rows)),
        SummaryItem("Sessions completed", sum(r["completed"] for r in rows)),
        SummaryItem("No-shows", sum(r["no_show"] for r in rows)),
        SummaryItem("Plans assigned", sum(r["workout_plans"] + r["meal_plans"] for r in rows)),
    ]
    return result


# --- enquiries ----------------------------------------------------------------------------------


async def lead_sources(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    from app.modules.leads.models import Lead

    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        conds: list[ColumnElement[bool]] = [
            Lead.gym_id == gym.id,
            Lead.created_at >= lo,
            Lead.created_at < hi,
        ]
        if scope.branch_scope is not None:
            conds.append(or_(Lead.branch_id.is_(None), Lead.branch_id.in_(scope.branch_scope)))
        if (b := p.uuid("branch_id")) is not None:
            conds.append(Lead.branch_id == b)
        if (staff := p.uuid("assigned_to")) is not None:
            conds.append(Lead.assigned_to == staff)
        stats = (
            (
                await s.execute(
                    select(
                        Lead.source,
                        func.count(),
                        func.count().filter(Lead.status == "converted"),
                        func.count().filter(Lead.status == "lost"),
                        func.avg(
                            func.extract("epoch", Lead.converted_at - Lead.created_at) / 86400
                        ).filter(Lead.converted_at.is_not(None)),
                    )
                    .where(*conds)
                    .group_by(Lead.source)
                )
            )
            .tuples()
            .all()
        )
    labels = {
        "walk_in": "Walk-in",
        "phone_call": "Phone call",
        "whatsapp": "WhatsApp",
        "website": "Website",
        "referral": "Referral",
        "social_media": "Social media",
        "other": "Other",
    }
    rows: list[dict[str, Any]] = []
    for source, total, conv, lost, days in stats:
        rows.append(
            {
                "source": labels.get(source, source),
                "enquiries": int(total),
                "joined": int(conv),
                "lost": int(lost),
                "open": int(total) - int(conv) - int(lost),
                "conversion": _pct(int(conv), int(total)),
                "days_to_join": round(float(days), 1) if days is not None else None,
            }
        )
    rows.sort(key=lambda r: -r["enquiries"])
    total = sum(r["enquiries"] for r in rows)
    joined = sum(r["joined"] for r in rows)
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Enquiries", total),
        SummaryItem("Joined", joined),
        SummaryItem("Lost", sum(r["lost"] for r in rows)),
        SummaryItem("Conversion", _pct(joined, total), "percent"),
    ]
    result.notes.append("Enquiries created in the period, with their status today.")
    return result


async def followup_performance(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    from app.modules.leads.models import Lead, LeadFollowup

    async with res.db.tenant_transaction(scope.gym_id) as s:  # type: ignore[arg-type]
        gym = await _gym(s, scope)
        lo, hi = _bounds(gym, p)
        conds: list[ColumnElement[bool]] = [
            LeadFollowup.gym_id == gym.id,
            LeadFollowup.due_at >= lo,
            LeadFollowup.due_at < hi,
        ]
        if scope.branch_scope is not None:
            conds.append(or_(Lead.branch_id.is_(None), Lead.branch_id.in_(scope.branch_scope)))
        if (b := p.uuid("branch_id")) is not None:
            conds.append(Lead.branch_id == b)
        on_time = and_(
            LeadFollowup.done_at.is_not(None),
            LeadFollowup.done_at <= LeadFollowup.due_at + timedelta(hours=24),
        )
        now = utcnow()
        stats = (
            (
                await s.execute(
                    select(
                        LeadFollowup.assigned_to,
                        func.count(),
                        func.count().filter(LeadFollowup.done_at.is_not(None)),
                        func.count().filter(on_time),
                        func.count().filter(LeadFollowup.cancelled_at.is_not(None)),
                        func.count().filter(
                            LeadFollowup.done_at.is_(None),
                            LeadFollowup.cancelled_at.is_(None),
                            LeadFollowup.due_at < now,
                        ),
                    )
                    .join(Lead, and_(Lead.id == LeadFollowup.lead_id, Lead.gym_id == gym.id))
                    .where(*conds)
                    .group_by(LeadFollowup.assigned_to)
                )
            )
            .tuples()
            .all()
        )
        stats_rows = list(stats)
        staff = dict(
            (
                await s.execute(
                    select(GymUser.id, User.full_name)
                    .join(User, User.id == GymUser.user_id)
                    .where(
                        GymUser.gym_id == gym.id,
                        GymUser.id.in_({a for a, *_ in stats_rows if a is not None}),
                    )
                )
            )
            .tuples()
            .all()
        )
    rows: list[dict[str, Any]] = []
    for who, total, done, timely, cancelled, overdue in stats_rows:
        due = int(total) - int(cancelled)
        rows.append(
            {
                "staff": staff.get(who, "Unassigned") if who else "Unassigned",
                "scheduled": int(total),
                "done": int(done),
                "on_time": int(timely),
                "overdue": int(overdue),
                "cancelled": int(cancelled),
                "on_time_rate": _pct(int(timely), due),
            }
        )
    rows.sort(key=lambda r: -r["scheduled"])
    result = ReportResult(rows=rows, currency=gym.currency)
    result.summary = [
        SummaryItem("Follow-ups due", sum(r["scheduled"] - r["cancelled"] for r in rows)),
        SummaryItem("Done", sum(r["done"] for r in rows)),
        SummaryItem("Overdue now", sum(r["overdue"] for r in rows)),
        SummaryItem(
            "On time",
            _pct(
                sum(r["on_time"] for r in rows), sum(r["scheduled"] - r["cancelled"] for r in rows)
            ),
            "percent",
        ),
    ]
    result.notes.append("On time = completed within 24 hours of when it was due.")
    return result


# --- catalog ------------------------------------------------------------------------------------

MONEY: ColumnKind = "money"

register(
    ReportDef(
        key="payment_register",
        scope="gym",
        category="Revenue",
        title="Payments",
        description="Every payment received, with receipt numbers, methods and who recorded it.",
        columns=(
            Column("paid_at", "Paid at", "datetime"),
            Column("receipt_no", "Receipt"),
            Column("member", "Member"),
            Column("member_code", "Code"),
            Column("branch", "Branch"),
            Column("method", "Method"),
            Column("amount", "Amount", MONEY),
            Column("status", "Status", "status"),
            Column("reference", "Reference"),
            Column("recorded_by", "Recorded by"),
        ),
        filters=(
            RANGE,
            Filter("method", "Method", "select", METHODS),
            Filter("status", "Status", "select", (("recorded", "Recorded"), ("void", "Voided"))),
            BRANCH,
        ),
        run=payment_register,
        default_sort="paid_at",
        default_desc=True,
    ),
    ReportDef(
        key="outstanding_dues",
        scope="gym",
        category="Revenue",
        title="Outstanding dues",
        description="Members who still owe money on their memberships, largest balance first.",
        columns=(
            Column("member", "Member"),
            Column("member_code", "Code"),
            Column("phone", "Phone"),
            Column("branch", "Branch"),
            Column("status", "Member status", "status"),
            Column("plans", "Memberships"),
            Column("due", "Due", MONEY),
            Column("paid", "Paid", MONEY),
            Column("balance", "Balance", MONEY),
            Column("oldest_end", "Oldest end date", "date"),
            Column("days_overdue", "Days past end", "number"),
        ),
        filters=(BRANCH,),
        run=outstanding_dues,
        default_sort="balance",
        default_desc=True,
    ),
    ReportDef(
        key="revenue_by_plan",
        scope="gym",
        category="Revenue",
        title="Revenue by plan",
        description="Memberships sold, discounts and money collected per plan.",
        columns=(
            Column("plan", "Plan"),
            Column("sold", "Sold", "number"),
            Column("new", "New", "number"),
            Column("renewals", "Renewals", "number"),
            Column("booked", "Booked", MONEY),
            Column("discounts", "Discounts", MONEY),
            Column("collected", "Collected", MONEY),
            Column("share", "Share of collections", "percent"),
        ),
        filters=(RANGE, BRANCH),
        run=revenue_by_plan,
        advanced=True,
        default_sort="booked",
        default_desc=True,
    ),
    ReportDef(
        key="membership_sales",
        scope="gym",
        category="Memberships",
        title="Memberships sold",
        description="New memberships and renewals sold, with discounts and what is still owed.",
        columns=(
            Column("sold_at", "Sold at", "datetime"),
            Column("member", "Member"),
            Column("member_code", "Code"),
            Column("plan", "Plan"),
            Column("kind", "Type"),
            Column("start_date", "Starts", "date"),
            Column("end_date", "Ends", "date"),
            Column("price", "Price", MONEY),
            Column("discount", "Discount", MONEY),
            Column("due", "Due", MONEY),
            Column("paid", "Paid", MONEY),
            Column("balance", "Balance", MONEY),
            Column("status", "Status", "status"),
        ),
        filters=(
            RANGE,
            Filter("plan_id", "Plan", "membership_plan"),
            Filter("kind", "Type", "select", (("new", "New"), ("renewal", "Renewal"))),
            BRANCH,
        ),
        run=membership_sales,
        default_sort="sold_at",
        default_desc=True,
    ),
    ReportDef(
        key="expiring_memberships",
        scope="gym",
        category="Memberships",
        title="Expiring memberships",
        description="Memberships ending soon with no renewal booked yet: your call list.",
        columns=(
            Column("member", "Member"),
            Column("member_code", "Code"),
            Column("phone", "Phone"),
            Column("branch", "Branch"),
            Column("plan", "Plan"),
            Column("end_date", "Ends", "date"),
            Column("days_left", "Days left", "number"),
            Column("balance", "Unpaid", MONEY),
            Column("status", "Status", "status"),
        ),
        filters=(
            Filter(
                "within",
                "Ending within",
                "select",
                (("7", "7 days"), ("15", "15 days"), ("30", "30 days"), ("60", "60 days")),
                default="30",
            ),
            Filter(
                "include_lapsed",
                "Recently ended",
                "select",
                (("no", "Leave out"), ("yes", "Include last 30 days")),
                default="no",
            ),
            BRANCH,
        ),
        run=expiring_memberships,
        default_sort="end_date",
    ),
    ReportDef(
        key="renewal_rate",
        scope="gym",
        category="Memberships",
        title="Renewal rate",
        description="Of the memberships that ended, how many were renewed, per plan.",
        columns=(
            Column("plan", "Plan"),
            Column("ended", "Ended", "number"),
            Column("renewed", "Renewed", "number"),
            Column("lapsed", "Lapsed", "number"),
            Column("renewal_rate", "Renewal rate", "percent"),
        ),
        filters=(RANGE, Filter("plan_id", "Plan", "membership_plan"), BRANCH),
        run=renewal_rate,
        advanced=True,
        default_sort="ended",
        default_desc=True,
    ),
    ReportDef(
        key="member_register",
        scope="gym",
        category="Members",
        title="Member list",
        description="All members with their status, current plan and app access.",
        columns=(
            Column("member_code", "Code"),
            Column("member", "Name"),
            Column("phone", "Phone"),
            Column("email", "Email"),
            Column("status", "Status", "status"),
            Column("joined_on", "Joined", "date"),
            Column("branch", "Branch"),
            Column("plan", "Current plan"),
            Column("plan_end", "Plan ends", "date"),
            Column("app_access", "App access"),
        ),
        filters=(
            Filter(
                "status",
                "Status",
                "select",
                (
                    ("active", "Active"),
                    ("grace", "Grace"),
                    ("frozen", "Frozen"),
                    ("scheduled", "Starting soon"),
                    ("expired", "Expired"),
                    ("none", "No membership"),
                ),
            ),
            RANGE_OPTIONAL,
            BRANCH,
        ),
        run=member_register,
        default_sort="joined_on",
        default_desc=True,
    ),
    ReportDef(
        key="inactive_members",
        scope="gym",
        category="Members",
        title="Members not visiting",
        description="Members with a live membership who haven't checked in recently.",
        columns=(
            Column("member", "Member"),
            Column("member_code", "Code"),
            Column("phone", "Phone"),
            Column("branch", "Branch"),
            Column("status", "Status", "status"),
            Column("last_visit", "Last visit", "date"),
            Column("days_since", "Days since", "number"),
        ),
        filters=(
            Filter(
                "days",
                "No visit for",
                "select",
                (("7", "7+ days"), ("14", "14+ days"), ("30", "30+ days"), ("60", "60+ days")),
                default="14",
            ),
            BRANCH,
        ),
        run=inactive_members,
        advanced=True,
        default_sort="days_since",
        default_desc=True,
    ),
    ReportDef(
        key="attendance_daily",
        scope="gym",
        category="Attendance",
        title="Daily attendance",
        description="Visits, distinct members and average stay for each day.",
        columns=(
            Column("date", "Date", "date"),
            Column("weekday", "Day"),
            Column("visits", "Visits", "number"),
            Column("members", "Members", "number"),
            Column("device", "By device", "number"),
            Column("manual", "Manual", "number"),
            Column("avg_minutes", "Avg. stay (min)", "number"),
        ),
        filters=(RANGE, BRANCH),
        run=attendance_daily,
        advanced=True,
        default_sort="date",
    ),
    ReportDef(
        key="trainer_activity",
        scope="gym",
        category="Trainers",
        title="Trainer activity",
        description="Assigned members, personal-training sessions and plans per trainer.",
        columns=(
            Column("trainer", "Trainer"),
            Column("members", "Members now", "number"),
            Column("sessions", "Sessions", "number"),
            Column("completed", "Completed", "number"),
            Column("no_show", "No-shows", "number"),
            Column("cancelled", "Cancelled", "number"),
            Column("completion_rate", "Show-up rate", "percent"),
            Column("workout_plans", "Workout plans", "number"),
            Column("meal_plans", "Meal plans", "number"),
        ),
        filters=(RANGE,),
        run=trainer_activity,
        advanced=True,
        default_sort="completed",
        default_desc=True,
    ),
    ReportDef(
        key="lead_sources",
        scope="gym",
        category="Enquiries",
        title="Enquiries by source",
        description="Where enquiries came from and how many joined.",
        columns=(
            Column("source", "Source"),
            Column("enquiries", "Enquiries", "number"),
            Column("joined", "Joined", "number"),
            Column("lost", "Lost", "number"),
            Column("open", "Still open", "number"),
            Column("conversion", "Conversion", "percent"),
            Column("days_to_join", "Avg. days to join", "number"),
        ),
        filters=(RANGE, Filter("assigned_to", "Owner", "staff"), BRANCH),
        run=lead_sources,
        advanced=True,
        default_sort="enquiries",
        default_desc=True,
    ),
    ReportDef(
        key="followup_performance",
        scope="gym",
        category="Enquiries",
        title="Follow-up performance",
        description="Follow-ups due per staff member: done, on time, overdue.",
        columns=(
            Column("staff", "Staff"),
            Column("scheduled", "Scheduled", "number"),
            Column("done", "Done", "number"),
            Column("on_time", "On time", "number"),
            Column("overdue", "Overdue", "number"),
            Column("cancelled", "Cancelled", "number"),
            Column("on_time_rate", "On-time rate", "percent"),
        ),
        filters=(RANGE, BRANCH),
        run=followup_performance,
        advanced=True,
        default_sort="scheduled",
        default_desc=True,
    ),
)
