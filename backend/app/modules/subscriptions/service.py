"""Gym subscription lifecycle and manual SaaS billing.

State machine (all transitions write a ``gym_subscription_events`` row and an audit entry):

    trialing ──trial ends, price set──► active (period starts, invoice issued)
    trialing ──trial ends, no price───► expired
    active ──period ends───────────────► active (renewed: next period + invoice)
    active ──period ends, cancel flag──► cancelled
    active ──an issued invoice overdue─► past_due
    past_due ──overdue invoices paid───► active
    past_due ──grace period over───────► expired
    any open ──cancel now──────────────► cancelled

The gym's status mirrors the subscription (trial / active / past_due / expired) unless the
platform suspended or closed it. Changing plan takes effect immediately; there is no proration
(the next invoice uses the new price).
"""

import calendar
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.subscriptions.models import (
    OPEN_STATUSES,
    GymSubscription,
    GymSubscriptionEvent,
    InvoiceStatus,
    PlanStatus,
    PlatformInvoice,
    PlatformPayment,
    SaasPlan,
    SaasPlanPrice,
    SubscriptionStatus,
)
from app.modules.tenants.models import Gym, GymStatus
from app.security.context import AuthzCache

logger = structlog.stdlib.get_logger(__name__)

_MONTHS = {"month": 1, "quarter": 3, "year": 12}

GYM_STATUS_FOR: dict[str, GymStatus] = {
    SubscriptionStatus.TRIALING: GymStatus.TRIAL,
    SubscriptionStatus.ACTIVE: GymStatus.ACTIVE,
    SubscriptionStatus.PAST_DUE: GymStatus.PAST_DUE,
    SubscriptionStatus.CANCELLED: GymStatus.EXPIRED,
    SubscriptionStatus.EXPIRED: GymStatus.EXPIRED,
}


def add_months(value: datetime, months: int) -> datetime:
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def period_end(start: datetime, interval: str) -> datetime:
    return add_months(start, _MONTHS[interval])


def billing_dates(start: datetime, end: datetime, tz: str) -> tuple[date, date]:
    """First and last (inclusive) calendar day of a billing period, in the gym's time zone."""
    zone = ZoneInfo(tz)
    first = start.astimezone(zone).date()
    last = end.astimezone(zone).date() - timedelta(days=1)
    return first, max(first, last)


@dataclass
class LifecycleSummary:
    trials_converted: int = 0
    trials_expired: int = 0
    renewed: int = 0
    cancelled: int = 0
    past_due: int = 0
    expired: int = 0
    errors: list[str] = field(default_factory=list)


class SubscriptionService:
    def __init__(self, res: Resources) -> None:
        self.res = res
        self.settings = res.settings

    # --- helpers -----------------------------------------------------------------------

    async def _event(
        self,
        s: AsyncSession,
        sub: GymSubscription,
        event_type: str,
        from_status: str | None,
        actor: uuid.UUID | None,
        data: dict[str, Any] | None = None,
    ) -> None:
        s.add(
            GymSubscriptionEvent(
                gym_id=sub.gym_id,
                subscription_id=sub.id,
                event_type=event_type,
                from_status=from_status,
                to_status=sub.status,
                data=data,
                actor_user_id=actor,
            )
        )
        await audit.record(
            s,
            f"subscription.{event_type}",
            gym_id=sub.gym_id,
            actor_user_id=actor,
            entity_type="gym_subscription",
            entity_id=sub.id,
            changes={"from": from_status, "to": sub.status, **(data or {})},
        )

    async def _sync_gym_status(self, s: AsyncSession, gym_id: uuid.UUID, sub_status: str) -> bool:
        gym = await s.get_one(Gym, gym_id, with_for_update=True)
        if gym.status in (GymStatus.SUSPENDED, GymStatus.CLOSED):
            return False
        target = GYM_STATUS_FOR[sub_status]
        if gym.status == target:
            return False
        gym.status, gym.status_changed_at = target, utcnow()
        gym.status_reason = f"Subscription {sub_status}"
        return True

    async def _after_change(self, gym_id: uuid.UUID, status_changed: bool) -> None:
        await EntitlementService(self.res).invalidate()
        if status_changed:
            await AuthzCache(self.res).bump_gym(gym_id)

    async def _issue_invoice(
        self,
        s: AsyncSession,
        sub: GymSubscription,
        price: SaasPlanPrice,
        start: datetime,
        end: datetime,
        now: datetime,
        actor: uuid.UUID | None,
    ) -> PlatformInvoice:
        gym = await s.get_one(Gym, sub.gym_id)
        plan = await s.get_one(SaasPlan, sub.plan_id)
        # Billing dates are the gym's calendar days: a period that starts at 00:30 IST on 7 Dec
        # is 7 Dec, not the UTC date (6 Dec). The end is inclusive (7 Dec to 6 Jan).
        first_day, last_day = billing_dates(start, end, gym.timezone)
        seq = await s.scalar(text("SELECT nextval('platform_invoice_number_seq')"))
        tax_bp = self.settings.platform_tax_rate_bp
        subtotal = price.amount_minor
        tax = (subtotal * tax_bp + 5000) // 10000  # round half up
        invoice = PlatformInvoice(
            number=f"FOS-{now.year}-{int(seq or 0):06d}",
            gym_id=sub.gym_id,
            subscription_id=sub.id,
            status=InvoiceStatus.ISSUED,
            currency=price.currency,
            subtotal_minor=subtotal,
            tax_label=self.settings.platform_tax_label if tax_bp else None,
            tax_rate_bp=tax_bp,
            tax_minor=tax,
            total_minor=subtotal + tax,
            line_items=[
                {
                    "description": f"FitnessOS {plan.name} ({price.billing_interval}ly), "
                    f"{first_day.isoformat()} to {last_day.isoformat()}",
                    "quantity": 1,
                    "unit_amount_minor": subtotal,
                    "amount_minor": subtotal,
                }
            ],
            bill_to={
                "name": gym.name,
                "legal_name": gym.legal_name,
                "email": gym.contact_email,
                "country": gym.country,
            },
            period_start=first_day,
            period_end=last_day,
            issued_at=now,
            due_at=now + timedelta(days=self.settings.invoice_due_days),
            created_by=actor,
        )
        if invoice.total_minor == 0:
            invoice.status, invoice.paid_at = InvoiceStatus.PAID, now
        s.add(invoice)
        await s.flush()
        return invoice

    async def _start_period(
        self,
        s: AsyncSession,
        sub: GymSubscription,
        start: datetime,
        now: datetime,
        actor: uuid.UUID | None,
    ) -> None:
        if sub.price_id is None:
            raise ValidationFailedError(
                "A price is required to start a paid period", field="price_id"
            )
        price = await s.get_one(SaasPlanPrice, sub.price_id)
        end = period_end(start, price.billing_interval)
        sub.current_period_start, sub.current_period_end = start, end
        await self._issue_invoice(s, sub, price, start, end, now, actor)

    async def open_subscription(
        self, s: AsyncSession, gym_id: uuid.UUID, *, lock: bool = False
    ) -> GymSubscription | None:
        q = select(GymSubscription).where(
            GymSubscription.gym_id == gym_id, GymSubscription.status.in_(OPEN_STATUSES)
        )
        if lock:
            q = q.with_for_update()
        result: GymSubscription | None = await s.scalar(q)
        return result

    # --- platform actions --------------------------------------------------------------

    async def assign_plan(
        self,
        *,
        actor: uuid.UUID | None,
        gym_id: uuid.UUID,
        plan_id: uuid.UUID,
        price_id: uuid.UUID | None,
        start_trial: bool,
        session: AsyncSession | None = None,
    ) -> GymSubscription:
        """Start a subscription or change the plan of the open one. With ``session`` it runs in
        the caller's transaction (gym onboarding); otherwise in its own tenant transaction."""
        if session is not None:
            sub, changed = await self._assign(
                session, actor, gym_id, plan_id, price_id, start_trial
            )
            return sub
        async with self.res.db.tenant_transaction(gym_id) as s:
            sub, changed = await self._assign(s, actor, gym_id, plan_id, price_id, start_trial)
        await self._after_change(gym_id, changed)
        return sub

    async def _assign(
        self,
        s: AsyncSession,
        actor: uuid.UUID | None,
        gym_id: uuid.UUID,
        plan_id: uuid.UUID,
        price_id: uuid.UUID | None,
        start_trial: bool,
    ) -> tuple[GymSubscription, bool]:
        now = utcnow()
        if await s.get(Gym, gym_id) is None:
            raise NotFoundError("Gym not found")
        plan = await s.get(SaasPlan, plan_id)
        if plan is None or plan.status != PlanStatus.ACTIVE:
            raise ValidationFailedError("Choose an active plan", field="plan_id")
        if price_id is not None:
            price = await s.get(SaasPlanPrice, price_id)
            if price is None or price.plan_id != plan.id or not price.active:
                raise ValidationFailedError("Choose an active price of this plan", field="price_id")
        sub = await self.open_subscription(s, gym_id, lock=True)

        if sub is None:
            trial = start_trial and plan.trial_days > 0
            if not trial and price_id is None:
                raise ValidationFailedError(
                    "Pick a price, or start a trial on a plan that has trial days", field="price_id"
                )
            sub = GymSubscription(
                gym_id=gym_id,
                plan_id=plan.id,
                price_id=price_id,
                status=SubscriptionStatus.TRIALING if trial else SubscriptionStatus.ACTIVE,
                created_by=actor,
            )
            s.add(sub)
            await s.flush()
            if trial:
                sub.trial_ends_at = now + timedelta(days=plan.trial_days)
            else:
                await self._start_period(s, sub, now, now, actor)
            await self._event(
                s, sub, "trial_started" if trial else "started", None, actor, {"plan": plan.code}
            )
        else:
            previous_plan, previous_status = sub.plan_id, sub.status
            sub.plan_id, sub.price_id = plan.id, price_id or sub.price_id
            if sub.status == SubscriptionStatus.TRIALING and not start_trial:
                if sub.price_id is None:
                    raise ValidationFailedError("Pick a price to end the trial", field="price_id")
                sub.status, sub.trial_ends_at = SubscriptionStatus.ACTIVE, None
                await self._start_period(s, sub, now, now, actor)
            await self._event(
                s,
                sub,
                "plan_changed",
                previous_status,
                actor,
                {"from_plan": str(previous_plan), "plan": plan.code},
            )
        await s.flush()
        changed = await self._sync_gym_status(s, gym_id, sub.status)
        return sub, changed

    async def cancel(
        self, *, actor: uuid.UUID, gym_id: uuid.UUID, at_period_end: bool, reason: str
    ) -> GymSubscription:
        now = utcnow()
        async with self.res.db.tenant_transaction(gym_id) as s:
            sub = await self.open_subscription(s, gym_id, lock=True)
            if sub is None:
                raise ConflictError(
                    "This gym has no open subscription", code="INVALID_STATE_TRANSITION"
                )
            previous = sub.status
            if at_period_end and sub.status == SubscriptionStatus.ACTIVE:
                sub.cancel_at_period_end = True
                await self._event(s, sub, "cancel_scheduled", previous, actor, {"reason": reason})
                changed = False
            else:
                sub.status, sub.ended_at = SubscriptionStatus.CANCELLED, now
                await self._event(s, sub, "cancelled", previous, actor, {"reason": reason})
                changed = await self._sync_gym_status(s, gym_id, sub.status)
        await self._after_change(gym_id, changed)
        return sub

    async def resume(self, *, actor: uuid.UUID, gym_id: uuid.UUID) -> GymSubscription:
        async with self.res.db.tenant_transaction(gym_id) as s:
            sub = await self.open_subscription(s, gym_id, lock=True)
            if sub is None or not sub.cancel_at_period_end:
                raise ConflictError("No cancellation is scheduled", code="INVALID_STATE_TRANSITION")
            sub.cancel_at_period_end = False
            await self._event(s, sub, "cancel_withdrawn", sub.status, actor)
        return sub

    async def record_payment(
        self,
        *,
        actor: uuid.UUID,
        invoice_id: uuid.UUID,
        amount_minor: int,
        method: str,
        reference: str | None,
        received_at: datetime,
        idempotency_key: str,
    ) -> PlatformInvoice:
        async with self.res.db.global_transaction() as s:
            gym_id = await s.scalar(
                select(PlatformInvoice.gym_id).where(PlatformInvoice.id == invoice_id)
            )
        if gym_id is None:
            raise NotFoundError("Invoice not found")
        changed = False
        async with self.res.db.tenant_transaction(gym_id) as s:
            existing = await s.scalar(
                select(PlatformPayment).where(PlatformPayment.idempotency_key == idempotency_key)
            )
            if existing is not None:
                if existing.invoice_id != invoice_id or existing.amount_minor != amount_minor:
                    raise ConflictError(
                        "This Idempotency-Key was used for a different payment", code="CONFLICT"
                    )
                return await s.get_one(PlatformInvoice, invoice_id)

            invoice = await s.get_one(PlatformInvoice, invoice_id, with_for_update=True)
            if invoice.status != InvoiceStatus.ISSUED:
                raise ConflictError(
                    f"The invoice is {invoice.status}", code="INVALID_STATE_TRANSITION"
                )
            paid = int(
                await s.scalar(
                    select(func.coalesce(func.sum(PlatformPayment.amount_minor), 0)).where(
                        PlatformPayment.invoice_id == invoice.id,
                        PlatformPayment.status == "recorded",
                    )
                )
                or 0
            )
            outstanding = invoice.total_minor - paid
            if amount_minor > outstanding:
                raise ValidationFailedError(
                    f"Amount exceeds the outstanding {outstanding / 100:.2f} {invoice.currency}",
                    field="amount_minor",
                )
            s.add(
                PlatformPayment(
                    invoice_id=invoice.id,
                    gym_id=invoice.gym_id,
                    amount_minor=amount_minor,
                    currency=invoice.currency,
                    method=method,
                    reference=reference,
                    received_at=received_at,
                    idempotency_key=idempotency_key,
                    recorded_by=actor,
                )
            )
            await audit.record(
                s,
                "billing.payment_recorded",
                gym_id=invoice.gym_id,
                actor_user_id=actor,
                entity_type="platform_invoice",
                entity_id=invoice.id,
                changes={"amount_minor": amount_minor, "method": method},
            )
            if amount_minor == outstanding:
                invoice.status, invoice.paid_at = InvoiceStatus.PAID, utcnow()
                changed = await self._settle_if_current(s, invoice.gym_id, actor)
        await self._after_change(gym_id, changed)
        return invoice

    async def _settle_if_current(
        self, s: AsyncSession, gym_id: uuid.UUID, actor: uuid.UUID | None
    ) -> bool:
        """past_due → active once no issued invoice is overdue."""
        sub = await self.open_subscription(s, gym_id, lock=True)
        if sub is None or sub.status != SubscriptionStatus.PAST_DUE:
            return False
        overdue = await s.scalar(
            select(func.count()).where(
                PlatformInvoice.gym_id == gym_id,
                PlatformInvoice.status == InvoiceStatus.ISSUED,
                PlatformInvoice.due_at <= utcnow(),
            )
        )
        if overdue:
            return False
        sub.status, sub.past_due_since = SubscriptionStatus.ACTIVE, None
        await self._event(s, sub, "payment_settled", SubscriptionStatus.PAST_DUE, actor)
        return await self._sync_gym_status(s, gym_id, sub.status)

    async def void_invoice(
        self, *, actor: uuid.UUID, invoice_id: uuid.UUID, reason: str
    ) -> PlatformInvoice:
        async with self.res.db.global_transaction() as s:
            gym_id = await s.scalar(
                select(PlatformInvoice.gym_id).where(PlatformInvoice.id == invoice_id)
            )
        if gym_id is None:
            raise NotFoundError("Invoice not found")
        async with self.res.db.tenant_transaction(gym_id) as s:
            invoice = await s.get_one(PlatformInvoice, invoice_id, with_for_update=True)
            if invoice.status != InvoiceStatus.ISSUED:
                raise ConflictError(
                    "Only unpaid invoices can be voided", code="INVALID_STATE_TRANSITION"
                )
            payments = await s.scalar(
                select(func.count()).where(
                    PlatformPayment.invoice_id == invoice.id, PlatformPayment.status == "recorded"
                )
            )
            if payments:
                raise ConflictError(
                    "This invoice has payments recorded; it can't be voided",
                    code="INVALID_STATE_TRANSITION",
                )
            invoice.status, invoice.voided_at, invoice.void_reason = (
                InvoiceStatus.VOID,
                utcnow(),
                reason,
            )
            await audit.record(
                s,
                "billing.invoice_voided",
                gym_id=gym_id,
                actor_user_id=actor,
                entity_type="platform_invoice",
                entity_id=invoice.id,
                changes={"reason": reason},
            )
            changed = await self._settle_if_current(s, gym_id, actor)
        await self._after_change(gym_id, changed)
        return invoice

    # --- lifecycle job -----------------------------------------------------------------

    async def run_lifecycle(self, now: datetime | None = None) -> LifecycleSummary:
        """Idempotent; safe to run as often as wanted. Each subscription is processed in its own
        transaction so one bad row can't block the rest."""
        now = now or utcnow()
        summary = LifecycleSummary()
        async with self.res.db.global_transaction() as s:
            candidates = list(
                (
                    await s.execute(
                        select(GymSubscription.id, GymSubscription.gym_id).where(
                            GymSubscription.status.in_(OPEN_STATUSES)
                        )
                    )
                )
                .tuples()
                .all()
            )
        for sub_id, gym_id in candidates:
            try:
                async with self.res.db.tenant_transaction(gym_id) as s:
                    changed = await self._advance(s, sub_id, now, summary)
                await self._after_change(gym_id, changed)
            except Exception as exc:  # keep going; report at the end
                logger.exception("subscription_lifecycle_failed", subscription_id=str(sub_id))
                summary.errors.append(f"{sub_id}: {type(exc).__name__}")
        return summary

    async def _advance(
        self, s: AsyncSession, sub_id: uuid.UUID, now: datetime, summary: LifecycleSummary
    ) -> bool:
        sub = await s.get_one(GymSubscription, sub_id, with_for_update=True)
        start_status = sub.status

        if (
            sub.status == SubscriptionStatus.TRIALING
            and sub.trial_ends_at
            and sub.trial_ends_at <= now
        ):
            if sub.price_id is not None:
                sub.status, start = SubscriptionStatus.ACTIVE, sub.trial_ends_at
                await self._start_period(s, sub, start, now, None)
                await self._event(s, sub, "trial_converted", SubscriptionStatus.TRIALING, None)
                summary.trials_converted += 1
            else:
                sub.status, sub.ended_at = SubscriptionStatus.EXPIRED, now
                await self._event(s, sub, "trial_expired", SubscriptionStatus.TRIALING, None)
                summary.trials_expired += 1

        # Period roll-over (catch up at most a year of missed runs).
        for _ in range(12):
            if sub.status not in (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE):
                break
            if sub.current_period_end is None or sub.current_period_end > now:
                break
            if sub.cancel_at_period_end:
                previous = sub.status
                sub.status, sub.ended_at = SubscriptionStatus.CANCELLED, sub.current_period_end
                await self._event(s, sub, "cancelled", previous, None, {"at_period_end": True})
                summary.cancelled += 1
                break
            await self._start_period(s, sub, sub.current_period_end, now, None)
            await self._event(s, sub, "renewed", sub.status, None)
            summary.renewed += 1

        if sub.status == SubscriptionStatus.ACTIVE:
            overdue = await s.scalar(
                select(func.count()).where(
                    PlatformInvoice.gym_id == sub.gym_id,
                    PlatformInvoice.status == InvoiceStatus.ISSUED,
                    PlatformInvoice.due_at <= now,
                )
            )
            if overdue:
                sub.status, sub.past_due_since = SubscriptionStatus.PAST_DUE, now
                await self._event(s, sub, "past_due", SubscriptionStatus.ACTIVE, None)
                summary.past_due += 1

        grace = timedelta(days=self.settings.past_due_grace_days)
        if (
            sub.status == SubscriptionStatus.PAST_DUE
            and sub.past_due_since is not None
            and sub.past_due_since + grace <= now
        ):
            sub.status, sub.ended_at = SubscriptionStatus.EXPIRED, now
            await self._event(s, sub, "expired", SubscriptionStatus.PAST_DUE, None)
            summary.expired += 1

        if sub.status == start_status:
            return False
        await s.flush()
        return await self._sync_gym_status(s, sub.gym_id, sub.status)
