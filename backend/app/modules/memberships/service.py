"""Membership terms: selling, renewal, freezes, cancellation and the daily state refresh.

State is a pure function of the term and the gym-local date (``compute_state``):

    today < start                       → scheduled
    inside a freeze                     → frozen
    start ≤ today ≤ end                 → active
    end < today ≤ end + grace_days      → grace
    later                               → expired
    cancelled is terminal and set explicitly.

Freezes push ``end_date`` out by the frozen days (ending a freeze early gives the unused days
back). The member's cached ``status`` is the "best" state across their terms.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today, term_end
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.members.models import Member, MemberStatus
from app.modules.memberships.models import (
    LIVE_STATES,
    MembershipFreeze,
    MembershipPlan,
    MembershipStatusHistory,
    MemberSubscription,
    SubscriptionState,
)
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.tenants.models import Gym
from app.security.context import RequestContext

_PRIORITY = [
    SubscriptionState.ACTIVE,
    SubscriptionState.FROZEN,
    SubscriptionState.GRACE,
    SubscriptionState.SCHEDULED,
    SubscriptionState.EXPIRED,
]


def compute_state(sub: MemberSubscription, today: date, freezes: list[MembershipFreeze]) -> str:
    if sub.status == SubscriptionState.CANCELLED:
        return SubscriptionState.CANCELLED
    if today < sub.start_date:
        return SubscriptionState.SCHEDULED
    for fr in freezes:
        last = (fr.ended_early_on - timedelta(days=1)) if fr.ended_early_on else fr.end_date
        if fr.start_date <= today <= last:
            return SubscriptionState.FROZEN
    if today <= sub.end_date:
        return SubscriptionState.ACTIVE
    if today <= sub.end_date + timedelta(days=sub.grace_days):
        return SubscriptionState.GRACE
    return SubscriptionState.EXPIRED


async def paid_by_subscription(
    s: AsyncSession, gym_id: uuid.UUID, sub_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not sub_ids:
        return {}
    rows = await s.execute(
        select(PaymentAllocation.subscription_id, func.sum(PaymentAllocation.amount_minor))
        .join(
            Payment,
            (Payment.id == PaymentAllocation.payment_id)
            & (Payment.gym_id == PaymentAllocation.gym_id),
        )
        .where(
            PaymentAllocation.gym_id == gym_id,
            PaymentAllocation.subscription_id.in_(sub_ids),
            Payment.status == "recorded",
        )
        .group_by(PaymentAllocation.subscription_id)
    )
    return {sid: int(total) for sid, total in rows.tuples().all()}


@dataclass
class RefreshResult:
    changed: int = 0


class MembershipService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- helpers -----------------------------------------------------------------------

    @staticmethod
    async def _today(s: AsyncSession, gym_id: uuid.UUID) -> date:
        gym = await s.get_one(Gym, gym_id)
        return local_today(gym.timezone)

    @staticmethod
    async def _member(s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID) -> Member:
        q = select(Member).where(
            Member.id == member_id, Member.gym_id == ctx.tenant_id, Member.deleted_at.is_(None)
        )
        if ctx.branch_scope is not None:
            q = q.where(
                (Member.home_branch_id.is_(None)) | (Member.home_branch_id.in_(ctx.branch_scope))
            )
        member = await s.scalar(q.with_for_update())
        if member is None:
            raise NotFoundError("Member not found")
        return member

    @staticmethod
    async def _subscription(
        s: AsyncSession, ctx: RequestContext, sub_id: uuid.UUID
    ) -> tuple[MemberSubscription, Member]:
        sub = await s.scalar(
            select(MemberSubscription)
            .where(MemberSubscription.id == sub_id, MemberSubscription.gym_id == ctx.tenant_id)
            .with_for_update()
        )
        if sub is None:
            raise NotFoundError("Membership not found")
        member = await MembershipService._member(s, ctx, sub.member_id)
        return sub, member

    @staticmethod
    async def _history(
        s: AsyncSession,
        sub: MemberSubscription,
        from_status: str | None,
        to_status: str,
        reason: str | None,
        actor: uuid.UUID | None,
    ) -> None:
        s.add(
            MembershipStatusHistory(
                gym_id=sub.gym_id,
                subscription_id=sub.id,
                from_status=from_status,
                to_status=to_status,
                reason=reason,
                actor_user_id=actor,
            )
        )

    async def refresh_member(
        self, s: AsyncSession, member: Member, today: date, actor: uuid.UUID | None = None
    ) -> int:
        """Recompute every term's state and the member's cached status. Returns changes."""
        subs = list(
            await s.scalars(
                select(MemberSubscription).where(
                    MemberSubscription.gym_id == member.gym_id,
                    MemberSubscription.member_id == member.id,
                )
            )
        )
        freezes: dict[uuid.UUID, list[MembershipFreeze]] = {}
        if subs:
            for fr in await s.scalars(
                select(MembershipFreeze).where(
                    MembershipFreeze.gym_id == member.gym_id,
                    MembershipFreeze.subscription_id.in_([x.id for x in subs]),
                )
            ):
                freezes.setdefault(fr.subscription_id, []).append(fr)
        changed = 0
        states: set[str] = set()
        for sub in subs:
            new = compute_state(sub, today, freezes.get(sub.id, []))
            if new != sub.status:
                await self._history(s, sub, sub.status, new, "scheduled update", actor)
                sub.status = new
                changed += 1
            states.add(sub.status)
        status = next((p.value for p in _PRIORITY if p in states), MemberStatus.NONE.value)
        if member.status != status:
            member.status = status
            changed += 1
        return changed

    # --- selling -----------------------------------------------------------------------

    async def sell(
        self,
        ctx: RequestContext,
        member_id: uuid.UUID,
        *,
        plan_id: uuid.UUID,
        start_date: date | None,
        discount_minor: int,
        discount_reason: str | None,
        renewal: bool = False,
    ) -> MemberSubscription:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            return await self.sell_in(
                s,
                ctx,
                member_id,
                plan_id=plan_id,
                start_date=start_date,
                discount_minor=discount_minor,
                discount_reason=discount_reason,
                renewal=renewal,
            )

    async def sell_in(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        member_id: uuid.UUID,
        *,
        plan_id: uuid.UUID,
        start_date: date | None,
        discount_minor: int,
        discount_reason: str | None,
        renewal: bool = False,
    ) -> MemberSubscription:
        gym_id = ctx.tenant_id
        today = await self._today(s, gym_id)
        member = await self._member(s, ctx, member_id)
        plan = await s.scalar(
            select(MembershipPlan).where(
                MembershipPlan.id == plan_id, MembershipPlan.gym_id == gym_id
            )
        )
        if plan is None:
            raise NotFoundError("Membership plan not found")
        if plan.status != "active":
            raise ValidationFailedError("This plan is archived", field="plan_id")
        if (
            plan.branch_ids is not None
            and member.home_branch_id is not None
            and member.home_branch_id not in plan.branch_ids
        ):
            raise ValidationFailedError(
                "This plan isn't sold at the member's home branch", field="plan_id"
            )
        gross = plan.price_minor + plan.registration_fee_minor
        if discount_minor > gross:
            raise ValidationFailedError("Discount exceeds the price", field="discount_minor")

        last = await s.scalar(
            select(MemberSubscription)
            .where(
                MemberSubscription.gym_id == gym_id,
                MemberSubscription.member_id == member.id,
                MemberSubscription.status.in_(LIVE_STATES),
            )
            .order_by(MemberSubscription.end_date.desc())
            .limit(1)
        )
        if start_date is None:
            start_date = max(today, last.end_date + timedelta(days=1)) if last else today
        if start_date < today - timedelta(days=31):
            raise ValidationFailedError(
                "Start date can be backdated by at most 31 days", field="start_date"
            )
        if last and start_date <= last.end_date:
            raise ConflictError(
                f"The member already has a membership until {last.end_date.isoformat()}. "
                "Start the new one after it (renewal) or cancel the current one.",
                code="OVERLAPPING_MEMBERSHIP",
            )
        # Registration fee applies only to a member's first term.
        had_any = await s.scalar(
            select(func.count()).where(
                MemberSubscription.gym_id == gym_id, MemberSubscription.member_id == member.id
            )
        )
        reg_fee = 0 if had_any else plan.registration_fee_minor
        due = max(0, plan.price_minor + reg_fee - discount_minor)
        sub = MemberSubscription(
            gym_id=gym_id,
            member_id=member.id,
            plan_id=plan.id,
            plan_name=plan.name,
            duration_value=plan.duration_value,
            duration_unit=plan.duration_unit,
            price_minor=plan.price_minor,
            registration_fee_minor=reg_fee,
            currency=plan.currency,
            freeze_max_days=plan.freeze_max_days,
            freeze_max_times=plan.freeze_max_times,
            grace_days=plan.grace_days,
            discount_minor=min(discount_minor, plan.price_minor + reg_fee),
            discount_reason=discount_reason,
            amount_due_minor=due,
            start_date=start_date,
            end_date=term_end(start_date, plan.duration_value, plan.duration_unit),
            status=SubscriptionState.SCHEDULED,
            renewed_from_id=last.id if (renewal and last) else None,
            created_by=ctx.user_id,
        )
        s.add(sub)
        await s.flush()
        sub.status = compute_state(sub, today, [])
        await self._history(s, sub, None, sub.status, "renewed" if renewal else "sold", ctx.user_id)
        await self.refresh_member(s, member, today, ctx.user_id)
        await audit.record(
            s,
            "membership.renewed" if renewal else "membership.sold",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="member_subscription",
            entity_id=sub.id,
            changes={
                "member_id": str(member.id),
                "plan": plan.name,
                "start": start_date.isoformat(),
                "amount_due_minor": due,
                "discount_minor": sub.discount_minor,
            },
            ip=ctx.ip,
        )
        return sub

    async def renew(
        self,
        ctx: RequestContext,
        member_id: uuid.UUID,
        *,
        plan_id: uuid.UUID | None,
        discount_minor: int,
        discount_reason: str | None,
    ) -> MemberSubscription:
        if plan_id is None:
            async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
                plan_id = await s.scalar(
                    select(MemberSubscription.plan_id)
                    .where(
                        MemberSubscription.gym_id == ctx.tenant_id,
                        MemberSubscription.member_id == member_id,
                    )
                    .order_by(MemberSubscription.end_date.desc())
                    .limit(1)
                )
            if plan_id is None:
                raise ValidationFailedError(
                    "Choose a plan for the first membership", field="plan_id"
                )
        return await self.sell(
            ctx,
            member_id,
            plan_id=plan_id,
            start_date=None,
            discount_minor=discount_minor,
            discount_reason=discount_reason,
            renewal=True,
        )

    # --- freezes -----------------------------------------------------------------------

    async def freeze(
        self,
        ctx: RequestContext,
        sub_id: uuid.UUID,
        *,
        start_date: date,
        end_date: date,
        reason: str | None,
    ) -> MemberSubscription:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            today = await self._today(s, gym_id)
            sub, member = await self._subscription(s, ctx, sub_id)
            if sub.status not in (SubscriptionState.ACTIVE, SubscriptionState.SCHEDULED):
                raise ConflictError(
                    "Only active or upcoming memberships can be frozen",
                    code="INVALID_STATE_TRANSITION",
                )
            if end_date < start_date:
                raise ValidationFailedError(
                    "The freeze must end on or after its start", field="end_date"
                )
            if start_date < today:
                raise ValidationFailedError("A freeze can't start in the past", field="start_date")
            if start_date > sub.end_date or start_date < sub.start_date:
                raise ValidationFailedError(
                    "The freeze must start within the membership", field="start_date"
                )
            days = (end_date - start_date).days + 1
            if sub.freezes_used >= sub.freeze_max_times:
                raise ValidationFailedError(
                    f"This membership allows {sub.freeze_max_times} freeze(s)", field="start_date"
                )
            if sub.freeze_days_used + days > sub.freeze_max_days:
                left = sub.freeze_max_days - sub.freeze_days_used
                raise ValidationFailedError(f"Only {left} freeze day(s) left", field="end_date")
            overlap = await s.scalar(
                select(func.count()).where(
                    MembershipFreeze.gym_id == gym_id,
                    MembershipFreeze.subscription_id == sub.id,
                    MembershipFreeze.ended_early_on.is_(None),
                    MembershipFreeze.start_date <= end_date,
                    MembershipFreeze.end_date >= start_date,
                )
            )
            if overlap:
                raise ConflictError("This overlaps an existing freeze", code="OVERLAPPING_FREEZE")
            s.add(
                MembershipFreeze(
                    gym_id=gym_id,
                    subscription_id=sub.id,
                    start_date=start_date,
                    end_date=end_date,
                    reason=reason,
                    created_by=ctx.user_id,
                )
            )
            sub.end_date += timedelta(days=days)
            sub.freezes_used += 1
            sub.freeze_days_used += days
            await s.flush()
            await self.refresh_member(s, member, today, ctx.user_id)
            await audit.record(
                s,
                "membership.frozen",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="member_subscription",
                entity_id=sub.id,
                changes={"from": start_date.isoformat(), "to": end_date.isoformat(), "days": days},
                ip=ctx.ip,
            )
            return sub

    async def unfreeze(self, ctx: RequestContext, sub_id: uuid.UUID) -> MemberSubscription:
        """End the current freeze today (or cancel an upcoming one); unused days are returned."""
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            today = await self._today(s, gym_id)
            sub, member = await self._subscription(s, ctx, sub_id)
            freeze = await s.scalar(
                select(MembershipFreeze)
                .where(
                    MembershipFreeze.gym_id == gym_id,
                    MembershipFreeze.subscription_id == sub.id,
                    MembershipFreeze.ended_early_on.is_(None),
                    MembershipFreeze.end_date >= today,
                )
                .order_by(MembershipFreeze.start_date)
                .limit(1)
                .with_for_update()
            )
            if freeze is None:
                raise ConflictError(
                    "There is no current or upcoming freeze", code="INVALID_STATE_TRANSITION"
                )
            if freeze.start_date > today:
                unused = (freeze.end_date - freeze.start_date).days + 1
                sub.freezes_used = max(0, sub.freezes_used - 1)
                await s.delete(freeze)
            else:
                unused = (freeze.end_date - today).days + 1
                freeze.ended_early_on = today
            sub.end_date -= timedelta(days=unused)
            sub.freeze_days_used = max(0, sub.freeze_days_used - unused)
            await s.flush()
            await self.refresh_member(s, member, today, ctx.user_id)
            await audit.record(
                s,
                "membership.unfrozen",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="member_subscription",
                entity_id=sub.id,
                changes={"days_returned": unused},
                ip=ctx.ip,
            )
            return sub

    async def cancel(
        self, ctx: RequestContext, sub_id: uuid.UUID, *, reason: str, waive_balance: bool
    ) -> MemberSubscription:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            today = await self._today(s, gym_id)
            sub, member = await self._subscription(s, ctx, sub_id)
            if sub.status in (SubscriptionState.CANCELLED, SubscriptionState.EXPIRED):
                raise ConflictError(
                    f"This membership is already {sub.status}", code="INVALID_STATE_TRANSITION"
                )
            previous = sub.status
            sub.status, sub.cancelled_at, sub.cancel_reason = (
                SubscriptionState.CANCELLED,
                utcnow(),
                reason,
            )
            waived = 0
            if waive_balance:
                paid = (await paid_by_subscription(s, gym_id, [sub.id])).get(sub.id, 0)
                waived = sub.amount_due_minor - paid
                sub.amount_due_minor = paid
            await self._history(s, sub, previous, sub.status, reason[:200], ctx.user_id)
            await self.refresh_member(s, member, today, ctx.user_id)
            await audit.record(
                s,
                "membership.cancelled",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="member_subscription",
                entity_id=sub.id,
                changes={"reason": reason, "waived_minor": waived},
                ip=ctx.ip,
            )
            return sub
