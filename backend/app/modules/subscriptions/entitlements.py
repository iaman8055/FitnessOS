"""Effective entitlements = open subscription's plan features ⊕ active per-gym overrides.

Semantics:
- Boolean feature: enabled only if the plan row says so (or an override sets it).
- Limit feature: plan row ``enabled`` + ``limit_value`` (NULL = unlimited); disabled = limit 0.
- No open subscription (trialing/active/past_due) → nothing is granted.

Cached in Redis per gym under a global version key; any change to plans, subscriptions or
overrides bumps the version (cheap, and plan edits affect many gyms at once).
"""

import contextlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Annotated, Any

import structlog
from fastapi import Depends
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import AppError
from app.core.resources import Resources, get_resources
from app.modules.subscriptions.catalog import BY_KEY, F
from app.modules.subscriptions.models import (
    OPEN_STATUSES,
    EntitlementOverride,
    FeatureKind,
    GymSubscription,
    SaasPlan,
    SaasPlanFeature,
)
from app.security.context import Guard, RequestContext, _mark, get_context

logger = structlog.stdlib.get_logger(__name__)

_VERSION_KEY = "fos:ent:ver"
_TTL = 300


class FeatureNotInPlanError(AppError):
    status_code, code, title = 403, "FEATURE_NOT_IN_PLAN", "Not included in your plan"

    def __init__(self, feature: str) -> None:
        spec = BY_KEY.get(feature)
        name = spec.name if spec else feature
        super().__init__(f"{name} isn't included in this gym's plan.")
        self.extra = {"feature": feature}


class UsageLimitReachedError(AppError):
    status_code, code, title = 422, "USAGE_LIMIT_REACHED", "Plan limit reached"

    def __init__(self, feature: str, limit: int, current: int) -> None:
        spec = BY_KEY.get(feature)
        name = (spec.name if spec else feature).lower()
        super().__init__(f"Your plan allows {limit} {name}. Upgrade the plan to add more.")
        self.extra = {"feature": feature, "limit": limit, "current": current}


@dataclass(frozen=True, slots=True)
class Entitlement:
    key: str
    kind: str
    enabled: bool
    limit: int | None  # limit features only; None = unlimited
    source: str  # plan | override | none


@dataclass
class Entitlements:
    gym_id: uuid.UUID
    subscription_status: str | None = None
    plan_code: str | None = None
    plan_name: str | None = None
    items: dict[str, Entitlement] = field(default_factory=dict)

    def enabled(self, key: str) -> bool:
        item = self.items.get(key)
        return bool(item and item.enabled)

    def limit(self, key: str) -> int | None:
        """Max allowed for a limit feature: None = unlimited, 0 = not available."""
        item = self.items.get(key)
        if item is None or not item.enabled:
            return 0
        return item.limit

    def to_json(self) -> str:
        d = asdict(self)
        d["gym_id"] = str(self.gym_id)
        return json.dumps(d)

    @classmethod
    def from_json(cls, raw: str) -> "Entitlements":
        d: dict[str, Any] = json.loads(raw)
        return cls(
            gym_id=uuid.UUID(d["gym_id"]),
            subscription_status=d["subscription_status"],
            plan_code=d["plan_code"],
            plan_name=d["plan_name"],
            items={k: Entitlement(**v) for k, v in d["items"].items()},
        )


async def compute(s: AsyncSession, gym_id: uuid.UUID, now: datetime | None = None) -> Entitlements:
    now = now or utcnow()
    result = Entitlements(gym_id=gym_id)
    row = (
        await s.execute(
            select(GymSubscription.status, SaasPlan.id, SaasPlan.code, SaasPlan.name)
            .join(SaasPlan, SaasPlan.id == GymSubscription.plan_id)
            .where(GymSubscription.gym_id == gym_id, GymSubscription.status.in_(OPEN_STATUSES))
        )
    ).one_or_none()
    plan_rows: dict[str, SaasPlanFeature] = {}
    if row is not None:
        result.subscription_status, plan_id, result.plan_code, result.plan_name = row
        plan_rows = {
            f.feature_key: f
            for f in await s.scalars(
                select(SaasPlanFeature).where(SaasPlanFeature.plan_id == plan_id)
            )
        }
    overrides = {
        o.feature_key: o
        for o in await s.scalars(
            select(EntitlementOverride).where(
                EntitlementOverride.gym_id == gym_id,
                EntitlementOverride.revoked_at.is_(None),
                or_(EntitlementOverride.expires_at.is_(None), EntitlementOverride.expires_at > now),
            )
        )
    }
    for key, spec in BY_KEY.items():
        is_limit = spec.kind == FeatureKind.LIMIT
        enabled, limit, source = False, (0 if is_limit else None), "none"
        plan_row = plan_rows.get(key) if row is not None else None
        if plan_row is not None:
            enabled, source = plan_row.enabled, "plan"
            limit = (
                plan_row.limit_value
                if (is_limit and plan_row.enabled)
                else (0 if is_limit else None)
            )
        override = overrides.get(key)
        # Overrides apply even without a plan only while a subscription is open.
        if override is not None and row is not None:
            source = "override"
            if override.enabled is not None:
                enabled = override.enabled
            if is_limit:
                if override.unlimited:
                    enabled, limit = True, None
                elif override.limit_value is not None:
                    enabled, limit = True, override.limit_value
                if not enabled:
                    limit = 0
        result.items[key] = Entitlement(key, spec.kind.value, enabled, limit, source)
    return result


class EntitlementService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def get(self, gym_id: uuid.UUID) -> Entitlements:
        redis = self.res.redis
        version: str | None
        try:
            version = str(await redis.get(_VERSION_KEY) or "0")
            cached = await redis.get(f"fos:ent:{version}:{gym_id}")
            if cached:
                return Entitlements.from_json(str(cached))
        except RedisError as exc:
            logger.warning("entitlement_cache_unavailable", error=type(exc).__name__)
            version = None
        async with self.res.db.global_transaction() as s:
            ents = await compute(s, gym_id)
        if version is not None:
            with contextlib.suppress(RedisError):
                await redis.set(f"fos:ent:{version}:{gym_id}", ents.to_json(), ex=_TTL)
        return ents

    async def invalidate(self) -> None:
        try:
            await self.res.redis.incr(_VERSION_KEY)
        except RedisError as exc:
            logger.warning("entitlement_cache_unavailable", op="bump", error=type(exc).__name__)


def require_feature(feature: F) -> Guard:
    """Route guard: the bound gym's plan must include ``feature``. Use alongside a permission
    guard (this one alone does not authorise anything)."""

    async def guard(
        ctx: Annotated[RequestContext, Depends(get_context)],
        res: Annotated[Resources, Depends(get_resources)],
    ) -> RequestContext:
        if ctx.gym_id is None:
            raise FeatureNotInPlanError(feature.value)
        if not (await EntitlementService(res).get(ctx.gym_id)).enabled(feature.value):
            raise FeatureNotInPlanError(feature.value)
        return ctx

    guard.__name__ = f"require_feature_{feature.value.replace('.', '_')}"
    return _mark(guard, "feature", feature.value)


async def enforce_limit(
    s: AsyncSession,
    ents: Entitlements,
    feature: F,
    count_stmt: Any,
    adding: int = 1,
) -> None:
    """Check a usage limit inside the caller's transaction. A per-(gym, feature) advisory lock
    serialises concurrent creates so two requests can't both slip under the limit."""
    limit = ents.limit(feature.value)
    if limit is None:
        return
    await s.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"{ents.gym_id}:{feature.value}"},
    )
    current = int(await s.scalar(count_stmt) or 0)
    if current + adding > limit:
        raise UsageLimitReachedError(feature.value, limit, current)


def count_of(stmt: Any) -> Any:
    return select(func.count()).select_from(stmt.subquery())
