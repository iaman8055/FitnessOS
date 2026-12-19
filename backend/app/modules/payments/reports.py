"""Membership and payment reports for a gym-local date range. Totals come straight from the
ledger tables (payments, allocations, terms), so they reconcile with member balances."""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import and_, func, select

from app.core.dates import local_day_bounds, local_today
from app.core.resources import Resources
from app.modules.members.models import Member
from app.modules.memberships.models import LIVE_STATES, MemberSubscription, SubscriptionState
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.tenants.models import Gym


@dataclass
class PaymentsReport:
    currency: str
    collected_minor: int = 0
    payments: int = 0
    voided_minor: int = 0
    voided: int = 0
    by_method: dict[str, int] = field(default_factory=dict)
    by_day: list[tuple[date, int]] = field(default_factory=list)


@dataclass
class MembershipsReport:
    sold: int = 0
    renewals: int = 0
    booked_minor: int = 0
    discounts_minor: int = 0
    cancelled: int = 0
    ended: int = 0
    active_now: int = 0
    expiring_7_days: int = 0
    expiring_30_days: int = 0
    outstanding_minor: int = 0
    by_plan: list[tuple[str, int, int]] = field(default_factory=list)  # name, count, booked


async def payments_report(
    res: Resources, gym_id: uuid.UUID, start: date, end: date
) -> PaymentsReport:
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get_one(Gym, gym_id)
        lo, _ = local_day_bounds(start, gym.timezone)
        _, hi = local_day_bounds(end, gym.timezone)
        r = PaymentsReport(currency=gym.currency)
        base = and_(Payment.gym_id == gym_id, Payment.paid_at >= lo, Payment.paid_at < hi)
        for status, count, total in (
            (
                await s.execute(
                    select(
                        Payment.status,
                        func.count(),
                        func.coalesce(func.sum(Payment.amount_minor), 0),
                    )
                    .where(base)
                    .group_by(Payment.status)
                )
            )
            .tuples()
            .all()
        ):
            if status == "recorded":
                r.payments, r.collected_minor = count, int(total)
            else:
                r.voided, r.voided_minor = count, int(total)
        r.by_method = {
            m: int(t)
            for m, t in (
                await s.execute(
                    select(Payment.method, func.sum(Payment.amount_minor))
                    .where(base, Payment.status == "recorded")
                    .group_by(Payment.method)
                )
            )
            .tuples()
            .all()
        }
        day = func.date(func.timezone(gym.timezone, Payment.paid_at))
        per_day: dict[date, int] = dict(
            (
                await s.execute(
                    select(day, func.sum(Payment.amount_minor))
                    .where(base, Payment.status == "recorded")
                    .group_by(day)
                )
            )
            .tuples()
            .all()
        )
        cursor = start
        while cursor <= end:
            r.by_day.append((cursor, int(per_day.get(cursor, 0))))
            cursor += timedelta(days=1)
        return r


async def memberships_report(
    res: Resources, gym_id: uuid.UUID, start: date, end: date
) -> MembershipsReport:
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get_one(Gym, gym_id)
        today = local_today(gym.timezone)
        lo, _ = local_day_bounds(start, gym.timezone)
        _, hi = local_day_bounds(end, gym.timezone)
        r = MembershipsReport()
        sold_in = and_(
            MemberSubscription.gym_id == gym_id,
            MemberSubscription.created_at >= lo,
            MemberSubscription.created_at < hi,
        )
        row = (
            await s.execute(
                select(
                    func.count(),
                    func.count().filter(MemberSubscription.renewed_from_id.is_not(None)),
                    func.coalesce(func.sum(MemberSubscription.amount_due_minor), 0),
                    func.coalesce(func.sum(MemberSubscription.discount_minor), 0),
                ).where(sold_in)
            )
        ).one()
        r.sold, r.renewals, r.booked_minor, r.discounts_minor = (
            int(row[0]),
            int(row[1]),
            int(row[2]),
            int(row[3]),
        )
        r.by_plan = [
            (name, int(c), int(t))
            for name, c, t in (
                await s.execute(
                    select(
                        MemberSubscription.plan_name,
                        func.count(),
                        func.coalesce(func.sum(MemberSubscription.amount_due_minor), 0),
                    )
                    .where(sold_in)
                    .group_by(MemberSubscription.plan_name)
                    .order_by(func.count().desc())
                )
            )
            .tuples()
            .all()
        ]
        r.cancelled = int(
            await s.scalar(
                select(func.count()).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.cancelled_at >= lo,
                    MemberSubscription.cancelled_at < hi,
                )
            )
            or 0
        )
        r.ended = int(
            await s.scalar(
                select(func.count()).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.end_date >= start,
                    MemberSubscription.end_date <= end,
                    MemberSubscription.status != SubscriptionState.CANCELLED,
                )
            )
            or 0
        )
        r.active_now = int(
            await s.scalar(
                select(func.count()).where(
                    Member.gym_id == gym_id,
                    Member.deleted_at.is_(None),
                    Member.status.in_(["active", "frozen", "grace"]),
                )
            )
            or 0
        )
        for days, attr in ((7, "expiring_7_days"), (30, "expiring_30_days")):
            count = await s.scalar(
                select(func.count()).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.status.in_(
                        [SubscriptionState.ACTIVE, SubscriptionState.FROZEN]
                    ),
                    MemberSubscription.end_date >= today,
                    MemberSubscription.end_date <= today + timedelta(days=days),
                )
            )
            setattr(r, attr, int(count or 0))
        paid = (
            select(func.coalesce(func.sum(PaymentAllocation.amount_minor), 0))
            .join(
                Payment, and_(Payment.id == PaymentAllocation.payment_id, Payment.gym_id == gym_id)
            )
            .where(
                PaymentAllocation.gym_id == gym_id,
                PaymentAllocation.subscription_id == MemberSubscription.id,
                Payment.status == "recorded",
            )
            .scalar_subquery()
        )
        r.outstanding_minor = int(
            await s.scalar(
                select(
                    func.coalesce(func.sum(MemberSubscription.amount_due_minor - paid), 0)
                ).where(
                    MemberSubscription.gym_id == gym_id,
                    MemberSubscription.status.in_([*LIVE_STATES, SubscriptionState.EXPIRED]),
                )
            )
            or 0
        )
        return r
