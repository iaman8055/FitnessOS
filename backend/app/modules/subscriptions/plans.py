"""SaaS plan catalogue management (platform admin)."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.subscriptions.catalog import BY_KEY
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.subscriptions.models import (
    OPEN_STATUSES,
    FeatureKind,
    GymSubscription,
    SaasPlan,
    SaasPlanFeature,
    SaasPlanPrice,
)
from app.security.context import RequestContext


@dataclass(frozen=True, slots=True)
class PlanBundle:
    plan: SaasPlan
    prices: list[SaasPlanPrice]
    features: list[SaasPlanFeature]
    subscribers: int


@dataclass(frozen=True, slots=True)
class FeatureSetting:
    feature_key: str
    enabled: bool
    limit_value: int | None


class PlanService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def list_plans(
        self, *, active_only: bool = False, public_only: bool = False
    ) -> list[PlanBundle]:
        async with self.res.db.global_transaction() as s:
            q = select(SaasPlan).order_by(SaasPlan.sort_order, SaasPlan.name)
            if active_only:
                q = q.where(SaasPlan.status == "active")
            if public_only:
                q = q.where(SaasPlan.is_public.is_(True))
            plans = list(await s.scalars(q))
            ids = [p.id for p in plans]
            prices: dict[uuid.UUID, list[SaasPlanPrice]] = {}
            features: dict[uuid.UUID, list[SaasPlanFeature]] = {}
            counts: dict[uuid.UUID, int] = {}
            if ids:
                for price in await s.scalars(
                    select(SaasPlanPrice)
                    .where(SaasPlanPrice.plan_id.in_(ids))
                    .order_by(SaasPlanPrice.active.desc(), SaasPlanPrice.created_at.desc())
                ):
                    prices.setdefault(price.plan_id, []).append(price)
                for feat in await s.scalars(
                    select(SaasPlanFeature).where(SaasPlanFeature.plan_id.in_(ids))
                ):
                    features.setdefault(feat.plan_id, []).append(feat)
                counts = dict(
                    (
                        await s.execute(
                            select(GymSubscription.plan_id, func.count())
                            .where(
                                GymSubscription.plan_id.in_(ids),
                                GymSubscription.status.in_(OPEN_STATUSES),
                            )
                            .group_by(GymSubscription.plan_id)
                        )
                    )
                    .tuples()
                    .all()
                )
        return [
            PlanBundle(p, prices.get(p.id, []), features.get(p.id, []), counts.get(p.id, 0))
            for p in plans
        ]

    async def get(self, plan_id: uuid.UUID) -> PlanBundle:
        for bundle in await self.list_plans():
            if bundle.plan.id == plan_id:
                return bundle
        raise NotFoundError("Plan not found")

    async def create(self, ctx: RequestContext, data: dict[str, Any]) -> uuid.UUID:
        async with self.res.db.global_transaction() as s:
            if await s.scalar(select(SaasPlan.id).where(SaasPlan.code == data["code"])):
                raise ConflictError("A plan with this code exists", code="DUPLICATE")
            plan = SaasPlan(**data)
            s.add(plan)
            await s.flush()
            # Start with every feature present but off, so the editor shows the full grid.
            for key, spec in BY_KEY.items():
                s.add(
                    SaasPlanFeature(
                        plan_id=plan.id,
                        feature_key=key,
                        enabled=False,
                        limit_value=0 if spec.kind == FeatureKind.LIMIT else None,
                    )
                )
            await audit.record(
                s,
                "platform.plan_created",
                gym_id=None,
                actor_user_id=ctx.user_id,
                entity_type="saas_plan",
                entity_id=plan.id,
                changes={"code": plan.code},
                ip=ctx.ip,
            )
            return plan.id

    async def update(
        self, ctx: RequestContext, plan_id: uuid.UUID, changes: dict[str, Any]
    ) -> None:
        async with self.res.db.global_transaction() as s:
            plan = await s.get(SaasPlan, plan_id, with_for_update=True)
            if plan is None:
                raise NotFoundError("Plan not found")
            if changes.get("status") == "active":
                has_price = await s.scalar(
                    select(func.count()).where(
                        SaasPlanPrice.plan_id == plan_id, SaasPlanPrice.active.is_(True)
                    )
                )
                if not has_price and not (changes.get("trial_days", plan.trial_days) > 0):
                    raise ValidationFailedError(
                        "Add a price (or trial days) before activating the plan", field="status"
                    )
            for key, value in changes.items():
                setattr(plan, key, value)
            await audit.record(
                s,
                "platform.plan_updated",
                gym_id=None,
                actor_user_id=ctx.user_id,
                entity_type="saas_plan",
                entity_id=plan.id,
                changes={k: str(v) for k, v in changes.items()},
                ip=ctx.ip,
            )
        await EntitlementService(self.res).invalidate()

    async def set_features(
        self, ctx: RequestContext, plan_id: uuid.UUID, settings: list[FeatureSetting]
    ) -> None:
        seen: set[str] = set()
        for item in settings:
            spec = BY_KEY.get(item.feature_key)
            if spec is None:
                raise ValidationFailedError(f"Unknown feature {item.feature_key}", field="features")
            if item.feature_key in seen:
                raise ValidationFailedError(f"{item.feature_key} listed twice", field="features")
            seen.add(item.feature_key)
            if spec.kind == FeatureKind.BOOLEAN and item.limit_value is not None:
                raise ValidationFailedError(
                    f"{spec.name} is on/off; it has no limit", field="features"
                )
        async with self.res.db.global_transaction() as s:
            plan = await s.get(SaasPlan, plan_id, with_for_update=True)
            if plan is None:
                raise NotFoundError("Plan not found")
            existing = {
                f.feature_key: f
                for f in await s.scalars(
                    select(SaasPlanFeature).where(SaasPlanFeature.plan_id == plan_id)
                )
            }
            diff: dict[str, str] = {}
            for item in settings:
                row = existing.get(item.feature_key)
                if row is None:
                    row = SaasPlanFeature(plan_id=plan_id, feature_key=item.feature_key)
                    s.add(row)
                before = f"{row.enabled}/{row.limit_value}"
                row.enabled, row.limit_value = item.enabled, item.limit_value
                after = f"{item.enabled}/{item.limit_value}"
                if before != after:
                    diff[item.feature_key] = f"{before} -> {after}"
            await audit.record(
                s,
                "platform.plan_features_updated",
                gym_id=None,
                actor_user_id=ctx.user_id,
                entity_type="saas_plan",
                entity_id=plan_id,
                changes=diff or None,
                ip=ctx.ip,
            )
        await EntitlementService(self.res).invalidate()

    async def add_price(
        self,
        ctx: RequestContext,
        plan_id: uuid.UUID,
        interval: str,
        amount_minor: int,
        currency: str,
    ) -> None:
        """New price for new subscribers. The previous active price for the same interval and
        currency is deactivated; existing subscriptions keep their (grandfathered) price."""
        async with self.res.db.global_transaction() as s:
            if await s.get(SaasPlan, plan_id) is None:
                raise NotFoundError("Plan not found")
            await s.execute(
                update(SaasPlanPrice)
                .where(
                    SaasPlanPrice.plan_id == plan_id,
                    SaasPlanPrice.billing_interval == interval,
                    SaasPlanPrice.currency == currency,
                    SaasPlanPrice.active.is_(True),
                )
                .values(active=False)
            )
            price = SaasPlanPrice(
                plan_id=plan_id,
                billing_interval=interval,
                amount_minor=amount_minor,
                currency=currency,
            )
            s.add(price)
            try:
                await s.flush()
            except IntegrityError as exc:
                raise ConflictError("A conflicting price was added at the same time") from exc
            await audit.record(
                s,
                "platform.plan_price_added",
                gym_id=None,
                actor_user_id=ctx.user_id,
                entity_type="saas_plan",
                entity_id=plan_id,
                changes={"interval": interval, "amount_minor": amount_minor, "currency": currency},
                ip=ctx.ip,
            )

    async def deactivate_price(
        self, ctx: RequestContext, plan_id: uuid.UUID, price_id: uuid.UUID
    ) -> None:
        async with self.res.db.global_transaction() as s:
            price = await s.get(SaasPlanPrice, price_id, with_for_update=True)
            if price is None or price.plan_id != plan_id:
                raise NotFoundError("Price not found")
            price.active = False
            await audit.record(
                s,
                "platform.plan_price_deactivated",
                gym_id=None,
                actor_user_id=ctx.user_id,
                entity_type="saas_plan",
                entity_id=plan_id,
                changes={"price_id": str(price_id)},
                ip=ctx.ip,
            )
