"""Usage counting (for limits) and the subscription overview shown to platform admins and owners."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.subscriptions.catalog import BY_KEY, F
from app.modules.subscriptions.entitlements import Entitlements, EntitlementService, compute
from app.modules.subscriptions.models import (
    EntitlementOverride,
    FeatureKind,
    GymSubscription,
    GymSubscriptionEvent,
    PlatformInvoice,
    PlatformPayment,
    SaasPlan,
    SaasPlanPrice,
)
from app.modules.tenants.models import Branch, GymUser, GymUserKind
from app.security.context import RequestContext

STAFF_KINDS = (GymUserKind.OWNER, GymUserKind.STAFF, GymUserKind.TRAINER)


def usage_query(gym_id: uuid.UUID, feature: F) -> Select[Any] | None:
    """SELECT count(*) of what a limit feature counts."""
    now = utcnow()

    def people(kinds: tuple[str, ...]) -> Select[Any]:
        active = select(GymUser.id.label("id")).where(
            GymUser.gym_id == gym_id, GymUser.kind.in_(kinds), GymUser.status == "active"
        )
        pending = select(Invitation.id.label("id")).where(
            Invitation.gym_id == gym_id,
            Invitation.kind.in_(kinds),
            Invitation.status == InvitationStatus.PENDING,
            Invitation.expires_at > now,
        )
        return select(func.count()).select_from(active.union_all(pending).subquery())

    if feature == F.STAFF_MAX:
        return people(tuple(k.value for k in STAFF_KINDS))
    if feature == F.MEMBERS_MAX:
        # Member records, plus app invitations that will create a record when accepted.
        from app.modules.members.models import Member

        records = select(Member.id.label("id")).where(
            Member.gym_id == gym_id, Member.deleted_at.is_(None)
        )
        unlinked = select(Invitation.id.label("id")).where(
            Invitation.gym_id == gym_id,
            Invitation.kind == GymUserKind.MEMBER,
            Invitation.member_id.is_(None),
            Invitation.status == InvitationStatus.PENDING,
            Invitation.expires_at > now,
        )
        return select(func.count()).select_from(records.union_all(unlinked).subquery())
    if feature == F.BRANCHES_MAX:
        return select(func.count()).where(Branch.gym_id == gym_id, Branch.status == "active")
    if feature == F.AI_GENERATIONS_MONTHLY:
        # Calendar month (UTC). Failed requests don't count against the gym's allowance.
        from app.modules.ai_plans.models import AiGenerationRequest

        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return select(func.count()).where(
            AiGenerationRequest.gym_id == gym_id,
            AiGenerationRequest.created_at >= month_start,
            AiGenerationRequest.status != "failed",
        )
    return None


async def usage(s: AsyncSession, gym_id: uuid.UUID) -> dict[str, int]:
    out: dict[str, int] = {}
    for key, spec in BY_KEY.items():
        if spec.kind != FeatureKind.LIMIT:
            continue
        stmt = usage_query(gym_id, F(key))
        out[key] = int(await s.scalar(stmt) or 0) if stmt is not None else 0
    return out


@dataclass(frozen=True, slots=True)
class InvoiceRow:
    invoice: PlatformInvoice
    paid_minor: int


@dataclass(frozen=True, slots=True)
class SubscriptionOverview:
    subscription: GymSubscription | None
    plan: SaasPlan | None
    price: SaasPlanPrice | None
    entitlements: Entitlements
    usage: dict[str, int]
    overrides: list[EntitlementOverride]
    events: list[GymSubscriptionEvent]
    invoices: list[InvoiceRow]


async def invoices_with_paid(
    s: AsyncSession, filters: list[Any], *, limit: int, offset: int = 0
) -> tuple[list[InvoiceRow], int]:
    paid = (
        select(
            PlatformPayment.invoice_id.label("invoice_id"),
            func.sum(PlatformPayment.amount_minor).label("paid"),
        )
        .where(PlatformPayment.status == "recorded")
        .group_by(PlatformPayment.invoice_id)
        .subquery()
    )
    total = await s.scalar(select(func.count()).select_from(PlatformInvoice).where(*filters))
    rows = await s.execute(
        select(PlatformInvoice, func.coalesce(paid.c.paid, 0))
        .outerjoin(paid, paid.c.invoice_id == PlatformInvoice.id)
        .where(*filters)
        .order_by(PlatformInvoice.issued_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [InvoiceRow(inv, int(p)) for inv, p in rows.tuples().all()], int(total or 0)


async def overview(
    res: Resources, gym_id: uuid.UUID, *, include_events: bool
) -> SubscriptionOverview:
    async with res.db.tenant_transaction(gym_id) as s:
        sub = await s.scalar(
            select(GymSubscription)
            .where(GymSubscription.gym_id == gym_id)
            .order_by(GymSubscription.created_at.desc())
            .limit(1)
        )
        plan = await s.get(SaasPlan, sub.plan_id) if sub else None
        price = await s.get(SaasPlanPrice, sub.price_id) if sub and sub.price_id else None
        ents = await compute(s, gym_id)
        used = await usage(s, gym_id)
        now = utcnow()
        overrides = list(
            await s.scalars(
                select(EntitlementOverride)
                .where(
                    EntitlementOverride.gym_id == gym_id,
                    EntitlementOverride.revoked_at.is_(None),
                    or_(
                        EntitlementOverride.expires_at.is_(None),
                        EntitlementOverride.expires_at > now,
                    ),
                )
                .order_by(EntitlementOverride.created_at.desc())
            )
        )
        events = (
            list(
                await s.scalars(
                    select(GymSubscriptionEvent)
                    .where(GymSubscriptionEvent.gym_id == gym_id)
                    .order_by(GymSubscriptionEvent.created_at.desc())
                    .limit(20)
                )
            )
            if include_events
            else []
        )
        invoices, _ = await invoices_with_paid(s, [PlatformInvoice.gym_id == gym_id], limit=24)
    return SubscriptionOverview(sub, plan, price, ents, used, overrides, events, invoices)


class OverrideService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def add(
        self,
        ctx: RequestContext,
        gym_id: uuid.UUID,
        *,
        feature_key: str,
        enabled: bool | None,
        limit_value: int | None,
        unlimited: bool,
        reason: str,
        expires_at: datetime | None,
    ) -> EntitlementOverride:
        spec = BY_KEY.get(feature_key)
        if spec is None:
            raise ValidationFailedError("Unknown feature", field="feature_key")
        if spec.kind == FeatureKind.BOOLEAN and (limit_value is not None or unlimited):
            raise ValidationFailedError(f"{spec.name} is on/off; set enabled", field="limit_value")
        if spec.kind == FeatureKind.BOOLEAN and enabled is None:
            raise ValidationFailedError("Choose on or off", field="enabled")
        if (
            spec.kind == FeatureKind.LIMIT
            and enabled is None
            and limit_value is None
            and not unlimited
        ):
            raise ValidationFailedError(
                "Set a limit, unlimited, or disable it", field="limit_value"
            )
        if expires_at is not None and expires_at <= utcnow():
            raise ValidationFailedError("Expiry must be in the future", field="expires_at")
        async with self.res.db.tenant_transaction(gym_id) as s:
            existing = await s.scalar(
                select(EntitlementOverride)
                .where(
                    EntitlementOverride.gym_id == gym_id,
                    EntitlementOverride.feature_key == feature_key,
                    EntitlementOverride.revoked_at.is_(None),
                )
                .with_for_update()
            )
            if existing is not None:
                existing.revoked_at = utcnow()
                await s.flush()
            row = EntitlementOverride(
                gym_id=gym_id,
                feature_key=feature_key,
                enabled=enabled,
                limit_value=limit_value,
                unlimited=unlimited,
                reason=reason,
                expires_at=expires_at,
                created_by=ctx.user_id,
            )
            s.add(row)
            await s.flush()
            await audit.record(
                s,
                "platform.entitlement_override_added",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="entitlement_override",
                entity_id=row.id,
                changes={
                    "feature": feature_key,
                    "enabled": enabled,
                    "limit_value": limit_value,
                    "unlimited": unlimited,
                    "reason": reason,
                },
                ip=ctx.ip,
            )
        await EntitlementService(self.res).invalidate()
        return row

    async def revoke(self, ctx: RequestContext, gym_id: uuid.UUID, override_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(gym_id) as s:
            row = await s.scalar(
                select(EntitlementOverride)
                .where(
                    and_(
                        EntitlementOverride.id == override_id,
                        EntitlementOverride.gym_id == gym_id,
                    )
                )
                .with_for_update()
            )
            if row is None:
                raise NotFoundError("Override not found")
            if row.revoked_at is not None:
                raise ConflictError("Already removed", code="INVALID_STATE_TRANSITION")
            row.revoked_at = utcnow()
            await audit.record(
                s,
                "platform.entitlement_override_removed",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="entitlement_override",
                entity_id=row.id,
                changes={"feature": row.feature_key},
                ip=ctx.ip,
            )
        await EntitlementService(self.res).invalidate()
