"""Recording and voiding member payments.

- ``Idempotency-Key`` is required: a retried request returns the original payment.
- Allocations: explicit, or automatic (oldest term with a balance first). Overpayment beyond the
  member's outstanding balance is refused (advance credit is not supported yet).
- Receipt numbers are gap-free per gym (``gym_sequences``), allocated in the same transaction.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.members.models import Member
from app.modules.memberships.models import MemberSubscription
from app.modules.memberships.service import paid_by_subscription
from app.modules.notifications.service import money_text, notify_member
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.payments.sequences import next_value
from app.security.context import RequestContext

METHOD_TEXT = {"upi": "UPI", "cash": "cash", "card": "card", "bank_transfer": "bank transfer"}


@dataclass(frozen=True, slots=True)
class AllocationIn:
    subscription_id: uuid.UUID
    amount_minor: int


async def outstanding_terms(
    s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID
) -> list[tuple[MemberSubscription, int]]:
    subs = list(
        await s.scalars(
            select(MemberSubscription)
            .where(MemberSubscription.gym_id == gym_id, MemberSubscription.member_id == member_id)
            .order_by(MemberSubscription.start_date)
        )
    )
    paid = await paid_by_subscription(s, gym_id, [x.id for x in subs])
    return [
        (x, x.amount_due_minor - paid.get(x.id, 0))
        for x in subs
        if x.amount_due_minor > paid.get(x.id, 0)
    ]


class PaymentService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def record(
        self,
        ctx: RequestContext,
        *,
        member_id: uuid.UUID,
        amount_minor: int,
        method: str,
        paid_at: datetime | None,
        reference: str | None,
        notes: str | None,
        allocations: list[AllocationIn] | None,
        idempotency_key: str,
    ) -> Payment:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            return await self.record_in(
                s,
                ctx,
                member_id=member_id,
                amount_minor=amount_minor,
                method=method,
                paid_at=paid_at,
                reference=reference,
                notes=notes,
                allocations=allocations,
                idempotency_key=idempotency_key,
            )

    async def record_in(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        *,
        member_id: uuid.UUID,
        amount_minor: int,
        method: str,
        paid_at: datetime | None,
        reference: str | None,
        notes: str | None,
        allocations: list[AllocationIn] | None,
        idempotency_key: str,
    ) -> Payment:
        gym_id = ctx.tenant_id
        existing = await s.scalar(
            select(Payment).where(
                Payment.gym_id == gym_id, Payment.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            if existing.member_id != member_id or existing.amount_minor != amount_minor:
                raise ConflictError("This Idempotency-Key was used for a different payment")
            return existing

        q = select(Member).where(
            Member.id == member_id, Member.gym_id == gym_id, Member.deleted_at.is_(None)
        )
        if ctx.branch_scope is not None:
            q = q.where(
                (Member.home_branch_id.is_(None)) | (Member.home_branch_id.in_(ctx.branch_scope))
            )
        member = await s.scalar(q.with_for_update())
        if member is None:
            raise NotFoundError("Member not found")

        open_terms = await outstanding_terms(s, gym_id, member.id)
        balance = {sub.id: (sub, due) for sub, due in open_terms}
        total_due = sum(due for _, due in open_terms)
        if total_due == 0:
            raise ValidationFailedError(
                "This member owes nothing. Sell or renew a membership first.",
                field="amount_minor",
            )
        if amount_minor > total_due:
            raise ValidationFailedError(
                f"Amount exceeds the outstanding balance of {total_due / 100:.2f}",
                field="amount_minor",
            )

        plan: list[AllocationIn] = []
        if allocations:
            if sum(a.amount_minor for a in allocations) != amount_minor:
                raise ValidationFailedError(
                    "Allocations must add up to the amount", field="allocations"
                )
            for a in allocations:
                entry = balance.get(a.subscription_id)
                if entry is None:
                    raise ValidationFailedError(
                        "That membership has no balance due", field="allocations"
                    )
                if a.amount_minor > entry[1]:
                    raise ValidationFailedError(
                        "An allocation exceeds that membership's balance", field="allocations"
                    )
            plan = allocations
        else:
            remaining = amount_minor
            for sub, due in open_terms:
                if remaining == 0:
                    break
                take = min(due, remaining)
                plan.append(AllocationIn(sub.id, take))
                remaining -= take

        currency = open_terms[0][0].currency
        number = await next_value(s, gym_id, "receipt")
        payment = Payment(
            gym_id=gym_id,
            member_id=member.id,
            amount_minor=amount_minor,
            currency=currency,
            method=method,
            paid_at=paid_at or utcnow(),
            reference=reference,
            notes=notes,
            receipt_no=f"R-{number:06d}",
            idempotency_key=idempotency_key,
            branch_id=member.home_branch_id,
            recorded_by=ctx.user_id,
        )
        s.add(payment)
        await s.flush()
        for a in plan:
            s.add(
                PaymentAllocation(
                    gym_id=gym_id,
                    payment_id=payment.id,
                    subscription_id=a.subscription_id,
                    amount_minor=a.amount_minor,
                )
            )
        await audit.record(
            s,
            "payment.recorded",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="payment",
            entity_id=payment.id,
            changes={
                "member_id": str(member.id),
                "amount_minor": amount_minor,
                "method": method,
                "receipt_no": payment.receipt_no,
            },
            ip=ctx.ip,
        )
        await notify_member(
            s,
            gym_id=gym_id,
            member_id=member.id,
            type="payment.received",
            variables={
                "amount": money_text(amount_minor, currency),
                "method": METHOD_TEXT.get(method, method.replace("_", " ")),
                "receipt_no": payment.receipt_no,
            },
            data={"payment_id": str(payment.id), "href": "/m/profile"},
            dedupe_key=f"payment:{payment.id}",
        )
        return payment

    async def void(self, ctx: RequestContext, payment_id: uuid.UUID, reason: str) -> Payment:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            payment = await s.scalar(
                select(Payment)
                .where(Payment.id == payment_id, Payment.gym_id == gym_id)
                .with_for_update()
            )
            if payment is None:
                raise NotFoundError("Payment not found")
            if payment.status == "void":
                raise ConflictError("This payment is already void", code="INVALID_STATE_TRANSITION")
            payment.status, payment.voided_at = "void", utcnow()
            payment.void_reason, payment.voided_by = reason, ctx.user_id
            await audit.record(
                s,
                "payment.voided",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="payment",
                entity_id=payment.id,
                changes={"reason": reason, "amount_minor": payment.amount_minor},
                ip=ctx.ip,
            )
            return payment
