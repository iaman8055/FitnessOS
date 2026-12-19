"""Platform report definitions (Phase 16, ADR-040). Cross-tenant reads use ``res.platform_db``
(the BYPASSRLS role), which by convention only platform_admin code touches (KI-13). Dates are
UTC calendar days."""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, select

from app.core.resources import Resources
from app.modules.reports.registry import (
    MAX_ROWS,
    Column,
    Filter,
    ParsedParams,
    ReportDef,
    ReportResult,
    RunScope,
    SummaryItem,
    register,
)
from app.modules.subscriptions.models import (
    OPEN_STATUSES,
    GymSubscription,
    PlatformInvoice,
    PlatformPayment,
    SaasPlan,
)
from app.modules.tenants.models import Gym, GymUser

GYM_STATUSES = (
    ("trial", "Trial"),
    ("active", "Active"),
    ("past_due", "Past due"),
    ("suspended", "Suspended"),
    ("expired", "Expired"),
    ("closed", "Closed"),
)


def _utc_bounds(p: ParsedParams) -> tuple[datetime, datetime]:
    assert p.start is not None and p.end is not None
    return (
        datetime.combine(p.start, time.min, tzinfo=UTC),
        datetime.combine(p.end + timedelta(days=1), time.min, tzinfo=UTC),
    )


def _main_currency(currencies: list[str]) -> str:
    return Counter(currencies).most_common(1)[0][0] if currencies else "INR"


async def gyms_register(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    current = (
        select(
            GymSubscription.gym_id,
            GymSubscription.status,
            GymSubscription.current_period_end,
            GymSubscription.trial_ends_at,
            SaasPlan.name.label("plan"),
        )
        .join(SaasPlan, SaasPlan.id == GymSubscription.plan_id)
        .where(GymSubscription.status.in_(OPEN_STATUSES))
        .subquery()
    )
    people = (
        select(
            GymUser.gym_id,
            func.count().filter(GymUser.kind == "member").label("members"),
            func.count().filter(GymUser.kind.in_(("owner", "staff"))).label("staff"),
            func.count().filter(GymUser.kind == "trainer").label("trainers"),
        )
        .where(GymUser.status == "active")
        .group_by(GymUser.gym_id)
        .subquery()
    )
    conds: list[ColumnElement[bool]] = []
    if (st := p.get("status")) is not None:
        conds.append(Gym.status == st)
    if (plan := p.uuid("plan_id")) is not None:
        conds.append(
            Gym.id.in_(
                select(GymSubscription.gym_id).where(
                    GymSubscription.plan_id == plan, GymSubscription.status.in_(OPEN_STATUSES)
                )
            )
        )
    if p.start is not None and p.end is not None:
        lo, hi = _utc_bounds(p)
        conds += [Gym.created_at >= lo, Gym.created_at < hi]
    async with res.platform_db.global_transaction() as s:
        rows_db = (
            (
                await s.execute(
                    select(
                        Gym,
                        current.c.plan,
                        current.c.status,
                        current.c.current_period_end,
                        current.c.trial_ends_at,
                        people.c.members,
                        people.c.staff,
                        people.c.trainers,
                    )
                    .outerjoin(current, current.c.gym_id == Gym.id)
                    .outerjoin(people, people.c.gym_id == Gym.id)
                    .where(*conds)
                    .order_by(Gym.created_at.desc())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        rows = [
            {
                "gym": g.name,
                "slug": g.slug,
                "status": g.status,
                "plan": plan,
                "subscription": sub_status,
                "renews_on": (period_end or trial_end).date()
                if (period_end or trial_end)
                else None,
                "members": int(members or 0),
                "staff": int(staff or 0),
                "trainers": int(trainers or 0),
                "city_country": g.country,
                "created_at": g.created_at,
            }
            for g, plan, sub_status, period_end, trial_end, members, staff, trainers in rows_db
        ]
    by_status = Counter(r["status"] for r in rows)
    result = ReportResult(rows=rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS)
    result.summary = [
        SummaryItem("Gyms", len(rows)),
        SummaryItem("Members (active)", sum(r["members"] for r in rows)),
    ] + [
        SummaryItem(label, by_status.get(key, 0))
        for key, label in GYM_STATUSES
        if by_status.get(key)
    ]
    return result


async def saas_payments(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    lo, hi = _utc_bounds(p)
    conds: list[ColumnElement[bool]] = [
        PlatformPayment.received_at >= lo,
        PlatformPayment.received_at < hi,
    ]
    if (st := p.get("status")) is not None:
        conds.append(PlatformPayment.status == st)
    async with res.platform_db.global_transaction() as s:
        rows_db = (
            (
                await s.execute(
                    select(PlatformPayment, Gym.name, PlatformInvoice.number)
                    .join(Gym, Gym.id == PlatformPayment.gym_id)
                    .join(PlatformInvoice, PlatformInvoice.id == PlatformPayment.invoice_id)
                    .where(*conds)
                    .order_by(PlatformPayment.received_at.desc())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        rows: list[dict[str, Any]] = [
            {
                "received_at": pay.received_at,
                "gym": gym_name,
                "invoice": number,
                "method": pay.method.replace("_", " "),
                "amount": pay.amount_minor,
                "currency": pay.currency,
                "status": "voided" if pay.status != "recorded" else "recorded",
                "reference": pay.reference,
            }
            for pay, gym_name, number in rows_db
        ]
    ok = [r for r in rows if r["status"] == "recorded"]
    totals: dict[str, int] = defaultdict(int)
    for r in ok:
        totals[r["currency"]] += r["amount"]
    result = ReportResult(rows=rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS)
    result.currency = _main_currency([r["currency"] for r in ok])
    result.summary = [SummaryItem("Payments", len(ok))] + [
        SummaryItem(f"Collected ({cur})", amount, "money", cur) for cur, amount in totals.items()
    ]
    return result


async def saas_invoices(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    lo, hi = _utc_bounds(p)
    conds: list[ColumnElement[bool]] = [
        PlatformInvoice.issued_at >= lo,
        PlatformInvoice.issued_at < hi,
    ]
    status = p.get("status")
    now = datetime.now(UTC)
    if status == "overdue":
        conds += [PlatformInvoice.status == "issued", PlatformInvoice.due_at < now]
    elif status is not None:
        conds.append(PlatformInvoice.status == status)
    async with res.platform_db.global_transaction() as s:
        paid = (
            select(func.coalesce(func.sum(PlatformPayment.amount_minor), 0))
            .where(
                PlatformPayment.invoice_id == PlatformInvoice.id,
                PlatformPayment.status == "recorded",
            )
            .scalar_subquery()
        )
        rows_db = (
            (
                await s.execute(
                    select(PlatformInvoice, Gym.name, paid)
                    .join(Gym, Gym.id == PlatformInvoice.gym_id)
                    .where(*conds)
                    .order_by(PlatformInvoice.issued_at.desc())
                    .limit(MAX_ROWS + 1)
                )
            )
            .tuples()
            .all()
        )
        rows: list[dict[str, Any]] = []
        for inv, gym_name, got in rows_db:
            overdue = inv.status == "issued" and inv.due_at < now
            rows.append(
                {
                    "number": inv.number,
                    "gym": gym_name,
                    "issued_at": inv.issued_at.date(),
                    "due_at": inv.due_at.date(),
                    "status": "overdue" if overdue else inv.status,
                    "subtotal": inv.subtotal_minor,
                    "tax": inv.tax_minor,
                    "total": inv.total_minor,
                    "paid": int(got),
                    "balance": 0 if inv.status == "void" else max(0, inv.total_minor - int(got)),
                    "currency": inv.currency,
                    "days_overdue": (now - inv.due_at).days if overdue else None,
                }
            )
    live = [r for r in rows if r["status"] != "void"]
    cur = _main_currency([r["currency"] for r in live])
    result = ReportResult(rows=rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS, currency=cur)
    result.summary = [
        SummaryItem("Invoices", len(live)),
        SummaryItem("Invoiced", sum(r["total"] for r in live if r["currency"] == cur), "money"),
        SummaryItem("Paid", sum(r["paid"] for r in live if r["currency"] == cur), "money"),
        SummaryItem(
            "Outstanding", sum(r["balance"] for r in live if r["currency"] == cur), "money"
        ),
        SummaryItem("Overdue invoices", sum(1 for r in live if r["status"] == "overdue")),
    ]
    if any(r["currency"] != cur for r in live):
        result.notes.append(f"Totals include {cur} invoices only; other currencies are listed.")
    return result


def _months(start: date, end: date) -> list[date]:
    out, cursor = [], start.replace(day=1)
    while cursor <= end:
        out.append(cursor)
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    return out


async def gym_growth(res: Resources, scope: RunScope, p: ParsedParams) -> ReportResult:
    assert p.start is not None and p.end is not None
    lo, hi = _utc_bounds(p)
    lo = lo.replace(day=1)
    month = func.date_trunc("month", Gym.created_at)
    async with res.platform_db.global_transaction() as s:
        new = {
            m.date(): int(n)
            for m, n in (
                await s.execute(
                    select(month, func.count())
                    .where(Gym.created_at >= lo, Gym.created_at < hi)
                    .group_by(month)
                )
            )
            .tuples()
            .all()
        }
        ended_month = func.date_trunc("month", GymSubscription.ended_at)
        churned = {
            m.date(): int(n)
            for m, n in (
                await s.execute(
                    select(ended_month, func.count(func.distinct(GymSubscription.gym_id)))
                    .where(
                        GymSubscription.ended_at >= lo,
                        GymSubscription.ended_at < hi,
                        GymSubscription.status.in_(("cancelled", "expired")),
                    )
                    .group_by(ended_month)
                )
            )
            .tuples()
            .all()
        }
        pay_month = func.date_trunc("month", PlatformPayment.received_at)
        collected_rows = list(
            (
                await s.execute(
                    select(
                        pay_month, PlatformPayment.currency, func.sum(PlatformPayment.amount_minor)
                    )
                    .where(
                        PlatformPayment.received_at >= lo,
                        PlatformPayment.received_at < hi,
                        PlatformPayment.status == "recorded",
                    )
                    .group_by(pay_month, PlatformPayment.currency)
                )
            )
            .tuples()
            .all()
        )
        total_before = int(
            await s.scalar(select(func.count()).select_from(Gym).where(Gym.created_at < lo)) or 0
        )
    cur = _main_currency([c for _, c, _ in collected_rows])
    collected = {m.date(): int(v) for m, c, v in collected_rows if c == cur}
    rows, running = [], total_before
    for m in _months(lo.date(), p.end):
        running += new.get(m, 0)
        rows.append(
            {
                "month": m.strftime("%Y-%m"),
                "new_gyms": new.get(m, 0),
                "churned": churned.get(m, 0),
                "total_gyms": running,
                "collected": collected.get(m, 0),
            }
        )
    result = ReportResult(rows=rows, currency=cur)
    result.summary = [
        SummaryItem("New gyms", sum(r["new_gyms"] for r in rows)),
        SummaryItem("Subscriptions ended", sum(r["churned"] for r in rows)),
        SummaryItem("Collected", sum(r["collected"] for r in rows), "money"),
    ]
    result.notes.append(
        "Total gyms counts every gym ever created up to that month, including closed ones."
    )
    return result


RANGE = Filter("range", "Dates", "date_range")

register(
    ReportDef(
        key="gyms",
        scope="platform",
        category="Gyms",
        title="Gyms",
        description="Every gym with its plan, subscription and people counts.",
        columns=(
            Column("gym", "Gym"),
            Column("slug", "Slug"),
            Column("status", "Status", "status"),
            Column("plan", "Plan"),
            Column("subscription", "Subscription", "status"),
            Column("renews_on", "Renews / trial ends", "date"),
            Column("members", "Members", "number"),
            Column("staff", "Staff", "number"),
            Column("trainers", "Trainers", "number"),
            Column("city_country", "Country"),
            Column("created_at", "Created", "datetime"),
        ),
        filters=(
            Filter("status", "Status", "select", GYM_STATUSES),
            Filter("plan_id", "Plan", "saas_plan"),
            Filter("range", "Created between", "date_range", default_days=None),
        ),
        run=gyms_register,
        default_sort="created_at",
        default_desc=True,
    ),
    ReportDef(
        key="gym_growth",
        scope="platform",
        category="Growth",
        title="Growth by month",
        description="New gyms, ended subscriptions and money collected each month.",
        columns=(
            Column("month", "Month"),
            Column("new_gyms", "New gyms", "number"),
            Column("churned", "Subscriptions ended", "number"),
            Column("total_gyms", "Gyms to date", "number"),
            Column("collected", "Collected", "money"),
        ),
        filters=(Filter("range", "Dates", "date_range", default_days=365),),
        run=gym_growth,
        default_sort="month",
    ),
    ReportDef(
        key="saas_invoices",
        scope="platform",
        category="Billing",
        title="Invoices",
        description="Subscription invoices issued, paid and outstanding.",
        columns=(
            Column("number", "Invoice"),
            Column("gym", "Gym"),
            Column("issued_at", "Issued", "date"),
            Column("due_at", "Due", "date"),
            Column("status", "Status", "status"),
            Column("subtotal", "Subtotal", "money", "currency"),
            Column("tax", "Tax", "money", "currency"),
            Column("total", "Total", "money", "currency"),
            Column("paid", "Paid", "money", "currency"),
            Column("balance", "Balance", "money", "currency"),
            Column("days_overdue", "Days overdue", "number"),
        ),
        filters=(
            RANGE,
            Filter(
                "status",
                "Status",
                "select",
                (("issued", "Unpaid"), ("overdue", "Overdue"), ("paid", "Paid"), ("void", "Void")),
            ),
        ),
        run=saas_invoices,
        default_sort="issued_at",
        default_desc=True,
    ),
    ReportDef(
        key="saas_payments",
        scope="platform",
        category="Billing",
        title="Payments received",
        description="Subscription payments recorded against invoices.",
        columns=(
            Column("received_at", "Received", "datetime"),
            Column("gym", "Gym"),
            Column("invoice", "Invoice"),
            Column("method", "Method"),
            Column("amount", "Amount", "money", "currency"),
            Column("status", "Status", "status"),
            Column("reference", "Reference"),
        ),
        filters=(
            RANGE,
            Filter("status", "Status", "select", (("recorded", "Recorded"), ("void", "Voided"))),
        ),
        run=saas_payments,
        default_sort="received_at",
        default_desc=True,
    ),
)
