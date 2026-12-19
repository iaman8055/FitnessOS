"""Subscription, plan and billing endpoints: ``platform_router`` (/platform, platform admins) and
``gym_router`` (/gym, owners with billing.read)."""

import uuid
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select

from app.core.clock import utcnow
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.resources import Resources, get_resources
from app.modules.subscriptions.models import PlatformInvoice
from app.modules.subscriptions.overview import OverrideService, invoices_with_paid, overview
from app.modules.subscriptions.permissions import BILLING_READ
from app.modules.subscriptions.plans import FeatureSetting, PlanService
from app.modules.subscriptions.schemas import (
    AssignPlan,
    CancelSubscription,
    FeatureOut,
    InvoiceOut,
    LifecycleOut,
    OverrideCreate,
    OverrideOut,
    PaymentCreate,
    PlanCreate,
    PlanFeaturesPut,
    PlanOut,
    PlanUpdate,
    PriceCreate,
    SubscriptionOverviewOut,
    VoidInvoice,
    catalog_out,
)
from app.modules.subscriptions.service import SubscriptionService
from app.modules.tenants.models import Gym
from app.schemas import Page
from app.security.context import RequestContext, platform_admin, require_permission

platform_router = APIRouter(tags=["platform-billing"])
gym_router = APIRouter(tags=["gym-billing"])

Admin = Annotated[RequestContext, Depends(platform_admin)]
Res = Annotated[Resources, Depends(get_resources)]


# --- catalog & plans -----------------------------------------------------------------------


@platform_router.get("/features", response_model=list[FeatureOut])
async def list_features(_: Admin) -> list[FeatureOut]:
    return catalog_out()


@platform_router.get("/plans", response_model=list[PlanOut])
async def list_plans(_: Admin, res: Res) -> list[PlanOut]:
    return [PlanOut.of(b) for b in await PlanService(res).list_plans()]


@platform_router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
async def create_plan(body: PlanCreate, ctx: Admin, res: Res) -> PlanOut:
    svc = PlanService(res)
    plan_id = await svc.create(ctx, body.model_dump())
    return PlanOut.of(await svc.get(plan_id))


@platform_router.get("/plans/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: uuid.UUID, _: Admin, res: Res) -> PlanOut:
    return PlanOut.of(await PlanService(res).get(plan_id))


@platform_router.patch("/plans/{plan_id}", response_model=PlanOut)
async def update_plan(plan_id: uuid.UUID, body: PlanUpdate, ctx: Admin, res: Res) -> PlanOut:
    svc = PlanService(res)
    await svc.update(ctx, plan_id, body.model_dump(exclude_unset=True))
    return PlanOut.of(await svc.get(plan_id))


@platform_router.put("/plans/{plan_id}/features", response_model=PlanOut)
async def set_plan_features(
    plan_id: uuid.UUID, body: PlanFeaturesPut, ctx: Admin, res: Res
) -> PlanOut:
    svc = PlanService(res)
    await svc.set_features(
        ctx,
        plan_id,
        [FeatureSetting(f.feature_key, f.enabled, f.limit_value) for f in body.features],
    )
    return PlanOut.of(await svc.get(plan_id))


@platform_router.post(
    "/plans/{plan_id}/prices", response_model=PlanOut, status_code=status.HTTP_201_CREATED
)
async def add_price(plan_id: uuid.UUID, body: PriceCreate, ctx: Admin, res: Res) -> PlanOut:
    svc = PlanService(res)
    await svc.add_price(ctx, plan_id, body.billing_interval, body.amount_minor, body.currency)
    return PlanOut.of(await svc.get(plan_id))


@platform_router.post("/plans/{plan_id}/prices/{price_id}/deactivate", response_model=PlanOut)
async def deactivate_price(
    plan_id: uuid.UUID, price_id: uuid.UUID, ctx: Admin, res: Res
) -> PlanOut:
    svc = PlanService(res)
    await svc.deactivate_price(ctx, plan_id, price_id)
    return PlanOut.of(await svc.get(plan_id))


# --- gym subscriptions ---------------------------------------------------------------------


async def _overview(res: Resources, gym_id: uuid.UUID, events: bool) -> SubscriptionOverviewOut:
    return SubscriptionOverviewOut.of(await overview(res, gym_id, include_events=events), utcnow())


@platform_router.get("/gyms/{gym_id}/subscription", response_model=SubscriptionOverviewOut)
async def gym_subscription(gym_id: uuid.UUID, _: Admin, res: Res) -> SubscriptionOverviewOut:
    async with res.db.global_transaction() as s:
        if await s.get(Gym, gym_id) is None:
            raise NotFoundError("Gym not found")
    return await _overview(res, gym_id, events=True)


@platform_router.post("/gyms/{gym_id}/subscription", response_model=SubscriptionOverviewOut)
async def assign_plan(
    gym_id: uuid.UUID, body: AssignPlan, ctx: Admin, res: Res
) -> SubscriptionOverviewOut:
    await SubscriptionService(res).assign_plan(
        actor=ctx.user_id,
        gym_id=gym_id,
        plan_id=body.plan_id,
        price_id=body.price_id,
        start_trial=body.start_trial,
    )
    return await _overview(res, gym_id, events=True)


@platform_router.post("/gyms/{gym_id}/subscription/cancel", response_model=SubscriptionOverviewOut)
async def cancel_subscription(
    gym_id: uuid.UUID, body: CancelSubscription, ctx: Admin, res: Res
) -> SubscriptionOverviewOut:
    await SubscriptionService(res).cancel(
        actor=ctx.user_id, gym_id=gym_id, at_period_end=body.at_period_end, reason=body.reason
    )
    return await _overview(res, gym_id, events=True)


@platform_router.post("/gyms/{gym_id}/subscription/resume", response_model=SubscriptionOverviewOut)
async def resume_subscription(gym_id: uuid.UUID, ctx: Admin, res: Res) -> SubscriptionOverviewOut:
    await SubscriptionService(res).resume(actor=ctx.user_id, gym_id=gym_id)
    return await _overview(res, gym_id, events=True)


@platform_router.post(
    "/gyms/{gym_id}/entitlement-overrides",
    response_model=OverrideOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_override(
    gym_id: uuid.UUID, body: OverrideCreate, ctx: Admin, res: Res
) -> OverrideOut:
    row = await OverrideService(res).add(ctx, gym_id, **body.model_dump())
    return OverrideOut.model_validate(row, from_attributes=True)


@platform_router.delete(
    "/gyms/{gym_id}/entitlement-overrides/{override_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_override(gym_id: uuid.UUID, override_id: uuid.UUID, ctx: Admin, res: Res) -> None:
    await OverrideService(res).revoke(ctx, gym_id, override_id)


# --- invoices & payments -------------------------------------------------------------------


@platform_router.get("/invoices", response_model=Page[InvoiceOut])
async def list_invoices(
    _: Admin,
    res: Res,
    gym_id: uuid.UUID | None = None,
    status_filter: Annotated[
        Literal["issued", "paid", "void", "overdue"] | None, Query(alias="status")
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[InvoiceOut]:
    now = utcnow()
    filters = []
    if gym_id:
        filters.append(PlatformInvoice.gym_id == gym_id)
    if status_filter == "overdue":
        filters += [PlatformInvoice.status == "issued", PlatformInvoice.due_at <= now]
    elif status_filter:
        filters.append(PlatformInvoice.status == status_filter)
    async with res.db.global_transaction() as s:
        rows, total = await invoices_with_paid(
            s, filters, limit=page_size, offset=(page - 1) * page_size
        )
        names = dict(
            (
                await s.execute(
                    select(Gym.id, Gym.name).where(Gym.id.in_({r.invoice.gym_id for r in rows}))
                )
            )
            .tuples()
            .all()
        )
    return Page(
        items=[InvoiceOut.of(r, now, names.get(r.invoice.gym_id)) for r in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@platform_router.post("/invoices/{invoice_id}/payments", response_model=InvoiceOut)
async def record_payment(
    invoice_id: uuid.UUID,
    body: PaymentCreate,
    ctx: Admin,
    res: Res,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> InvoiceOut:
    if not idempotency_key or not 8 <= len(idempotency_key) <= 128:
        raise ValidationFailedError(
            "Send an Idempotency-Key header (8-128 characters)", field="Idempotency-Key"
        )
    await SubscriptionService(res).record_payment(
        actor=ctx.user_id,
        invoice_id=invoice_id,
        amount_minor=body.amount_minor,
        method=body.method,
        reference=body.reference,
        received_at=body.received_at or utcnow(),
        idempotency_key=idempotency_key,
    )
    return await _invoice(res, invoice_id)


@platform_router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
async def void_invoice(
    invoice_id: uuid.UUID, body: VoidInvoice, ctx: Admin, res: Res
) -> InvoiceOut:
    await SubscriptionService(res).void_invoice(
        actor=ctx.user_id, invoice_id=invoice_id, reason=body.reason
    )
    return await _invoice(res, invoice_id)


async def _invoice(res: Resources, invoice_id: uuid.UUID) -> InvoiceOut:
    async with res.db.global_transaction() as s:
        rows, _ = await invoices_with_paid(s, [PlatformInvoice.id == invoice_id], limit=1)
        name = await s.scalar(select(Gym.name).where(Gym.id == rows[0].invoice.gym_id))
    return InvoiceOut.of(rows[0], utcnow(), name)


@platform_router.post("/billing/run-lifecycle", response_model=LifecycleOut)
async def run_lifecycle(_: Admin, res: Res) -> LifecycleOut:
    """Runs the hourly lifecycle job now (useful after recording payments or in development)."""
    return LifecycleOut(**asdict(await SubscriptionService(res).run_lifecycle()))


# --- gym side ------------------------------------------------------------------------------


@gym_router.get("/subscription", response_model=SubscriptionOverviewOut)
async def my_subscription(
    ctx: Annotated[RequestContext, Depends(require_permission(BILLING_READ))], res: Res
) -> SubscriptionOverviewOut:
    out = await _overview(res, ctx.tenant_id, events=False)
    # Owners don't need internal override reasons.
    for o in out.overrides:
        o.reason = ""
    return out
