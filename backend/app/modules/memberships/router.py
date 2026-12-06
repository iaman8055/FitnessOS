import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationFailedError
from app.core.resources import Resources, get_resources
from app.modules.audit import service as audit
from app.modules.members.schemas import MemberDetailOut, MembershipPlanOut
from app.modules.members.service import MemberService
from app.modules.memberships.daily import reminder_offsets
from app.modules.memberships.models import MembershipPlan, ReminderRule
from app.modules.memberships.permissions import (
    MEMBERSHIPS_MANAGE,
    MEMBERSHIPS_PLANS,
    MEMBERSHIPS_READ,
)
from app.modules.memberships.service import MembershipService
from app.modules.tenants.models import Branch, Gym
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission

plans_router = APIRouter(tags=["membership-plans"])
terms_router = APIRouter(tags=["memberships"])
reminders_router = APIRouter(tags=["memberships"])

Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(MEMBERSHIPS_READ))]
PlanEditor = Annotated[RequestContext, Depends(require_permission(MEMBERSHIPS_PLANS))]
Manager = Annotated[RequestContext, Depends(require_permission(MEMBERSHIPS_MANAGE))]


class MembershipPlanFields(StrictModel):
    description: str | None = Field(default=None, max_length=1000)
    registration_fee_minor: int = Field(default=0, ge=0, le=10_000_000_00)
    freeze_max_days: int = Field(default=0, ge=0, le=365)
    freeze_max_times: int = Field(default=0, ge=0, le=12)
    grace_days: int = Field(default=0, ge=0, le=60)
    includes_pt: bool = False
    pt_sessions: int | None = Field(default=None, ge=1, le=500)
    branch_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    sort_order: int = Field(default=0, ge=0, le=1000)


class MembershipPlanCreate(MembershipPlanFields):
    name: str = Field(min_length=2, max_length=80)
    duration_value: int = Field(ge=1, le=730)
    duration_unit: Literal["day", "month"]
    price_minor: int = Field(ge=0, le=10_000_000_00)


class MembershipPlanUpdate(StrictModel):
    """Price/duration edits apply to future sales only (terms snapshot their plan)."""

    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    duration_value: int | None = Field(default=None, ge=1, le=730)
    duration_unit: Literal["day", "month"] | None = None
    price_minor: int | None = Field(default=None, ge=0, le=10_000_000_00)
    registration_fee_minor: int | None = Field(default=None, ge=0, le=10_000_000_00)
    freeze_max_days: int | None = Field(default=None, ge=0, le=365)
    freeze_max_times: int | None = Field(default=None, ge=0, le=12)
    grace_days: int | None = Field(default=None, ge=0, le=60)
    includes_pt: bool | None = None
    pt_sessions: int | None = Field(default=None, ge=1, le=500)
    branch_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    status: Literal["active", "archived"] | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


async def _check_branches(s: AsyncSession, gym_id: uuid.UUID, ids: list[uuid.UUID] | None) -> None:
    if not ids:
        return
    found = set(
        await s.scalars(select(Branch.id).where(Branch.gym_id == gym_id, Branch.id.in_(set(ids))))
    )
    if found != set(ids):
        raise ValidationFailedError("Choose branches of this gym", field="branch_ids")


@plans_router.get("", response_model=list[MembershipPlanOut])
async def list_plans(
    ctx: Reader, res: Res, include_archived: bool = False
) -> list[MembershipPlanOut]:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        q = select(MembershipPlan).where(MembershipPlan.gym_id == ctx.tenant_id)
        if not include_archived:
            q = q.where(MembershipPlan.status == "active")
        rows = await s.scalars(
            q.order_by(MembershipPlan.status, MembershipPlan.sort_order, MembershipPlan.price_minor)
        )
        return [MembershipPlanOut.of(p) for p in rows]


@plans_router.post("", response_model=MembershipPlanOut, status_code=status.HTTP_201_CREATED)
async def create_plan(body: MembershipPlanCreate, ctx: PlanEditor, res: Res) -> MembershipPlanOut:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        await _check_branches(s, ctx.tenant_id, body.branch_ids)
        gym = await s.get_one(Gym, ctx.tenant_id)
        plan = MembershipPlan(
            gym_id=ctx.tenant_id, currency=gym.currency, status="active", **body.model_dump()
        )
        if not plan.includes_pt:
            plan.pt_sessions = None
        s.add(plan)
        await s.flush()
        await audit.record(
            s,
            "membership_plan.created",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="membership_plan",
            entity_id=plan.id,
            changes={"name": plan.name, "price_minor": plan.price_minor},
            ip=ctx.ip,
        )
        await s.refresh(plan)
        return MembershipPlanOut.of(plan)


@plans_router.patch("/{plan_id}", response_model=MembershipPlanOut)
async def update_plan(
    plan_id: uuid.UUID, body: MembershipPlanUpdate, ctx: PlanEditor, res: Res
) -> MembershipPlanOut:
    changes = body.model_dump(exclude_unset=True)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        plan = await s.scalar(
            select(MembershipPlan)
            .where(MembershipPlan.id == plan_id, MembershipPlan.gym_id == ctx.tenant_id)
            .with_for_update()
        )
        if plan is None:
            raise NotFoundError("Plan not found")
        if "branch_ids" in changes:
            await _check_branches(s, ctx.tenant_id, changes["branch_ids"])
        for key, value in changes.items():
            if value is None and key not in ("description", "pt_sessions", "branch_ids"):
                continue
            setattr(plan, key, value)
        if not plan.includes_pt:
            plan.pt_sessions = None
        await audit.record(
            s,
            "membership_plan.updated",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="membership_plan",
            entity_id=plan.id,
            changes={k: str(v) for k, v in changes.items()},
            ip=ctx.ip,
        )
        await s.flush()
        await s.refresh(plan)
        return MembershipPlanOut.of(plan)


# --- term actions --------------------------------------------------------------------------


class FreezeBody(StrictModel):
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _order(self) -> "FreezeBody":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class CancelBody(StrictModel):
    reason: str = Field(min_length=3, max_length=500)
    waive_balance: bool = Field(
        default=False, description="Write off any unpaid amount on this term"
    )


async def _member_detail(
    res: Resources, ctx: RequestContext, member_id: uuid.UUID
) -> MemberDetailOut:
    return MemberDetailOut.of(await MemberService(res).detail(ctx, member_id))


@terms_router.post("/{subscription_id}/freeze", response_model=MemberDetailOut)
async def freeze(
    subscription_id: uuid.UUID, body: FreezeBody, ctx: Manager, res: Res
) -> MemberDetailOut:
    sub = await MembershipService(res).freeze(
        ctx, subscription_id, start_date=body.start_date, end_date=body.end_date, reason=body.reason
    )
    return await _member_detail(res, ctx, sub.member_id)


@terms_router.post("/{subscription_id}/unfreeze", response_model=MemberDetailOut)
async def unfreeze(subscription_id: uuid.UUID, ctx: Manager, res: Res) -> MemberDetailOut:
    sub = await MembershipService(res).unfreeze(ctx, subscription_id)
    return await _member_detail(res, ctx, sub.member_id)


@terms_router.post("/{subscription_id}/cancel", response_model=MemberDetailOut)
async def cancel(
    subscription_id: uuid.UUID, body: CancelBody, ctx: Manager, res: Res
) -> MemberDetailOut:
    sub = await MembershipService(res).cancel(
        ctx, subscription_id, reason=body.reason, waive_balance=body.waive_balance
    )
    return await _member_detail(res, ctx, sub.member_id)


# --- reminder rules ------------------------------------------------------------------------


class ReminderRules(BaseModel):
    offsets: list[int] = Field(
        max_length=10,
        description=(
            "Days relative to the membership end date: "
            "-7 = a week before, 0 = on the day, 3 = three days after"
        ),
    )


@reminders_router.get("", response_model=ReminderRules)
async def get_reminder_rules(ctx: Manager, res: Res) -> ReminderRules:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        return ReminderRules(offsets=await reminder_offsets(s, ctx.tenant_id))


@reminders_router.put("", response_model=ReminderRules)
async def put_reminder_rules(body: ReminderRules, ctx: Manager, res: Res) -> ReminderRules:
    offsets = sorted(set(body.offsets))
    if any(o < -60 or o > 60 for o in offsets):
        raise ValidationFailedError("Offsets must be between -60 and 60 days", field="offsets")
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        await s.execute(delete(ReminderRule).where(ReminderRule.gym_id == ctx.tenant_id))
        # An empty list is stored as one disabled rule, so "no reminders" isn't read as "defaults".
        for o in offsets or [0]:
            s.add(ReminderRule(gym_id=ctx.tenant_id, offset_days=o, enabled=bool(offsets)))
        await audit.record(
            s,
            "reminder_rules.updated",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            changes={"offsets": offsets},
            ip=ctx.ip,
        )
    return ReminderRules(offsets=offsets)
