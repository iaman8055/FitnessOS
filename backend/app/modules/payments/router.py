import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dates import local_day_bounds, local_today
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.resources import Resources, get_resources
from app.modules.members.models import Member
from app.modules.members.schemas import Method, PaymentOut
from app.modules.memberships.models import MemberSubscription
from app.modules.payments.models import Payment, PaymentAllocation
from app.modules.payments.permissions import (
    PAYMENTS_READ,
    PAYMENTS_RECORD,
    PAYMENTS_VOID,
    REPORTS_READ,
)
from app.modules.payments.receipt import ReceiptData, render_receipt
from app.modules.payments.reports import memberships_report, payments_report
from app.modules.payments.service import AllocationIn, PaymentService
from app.modules.tenants.models import Gym
from app.schemas import Page, StrictModel
from app.security.context import RequestContext, require_permission

router = APIRouter(tags=["payments"])
reports_router = APIRouter(tags=["reports"])
Res = Annotated[Resources, Depends(get_resources)]
Reader = Annotated[RequestContext, Depends(require_permission(PAYMENTS_READ))]
Recorder = Annotated[RequestContext, Depends(require_permission(PAYMENTS_RECORD))]
Voider = Annotated[RequestContext, Depends(require_permission(PAYMENTS_VOID))]
ReportReader = Annotated[RequestContext, Depends(require_permission(REPORTS_READ))]


class AllocationBody(StrictModel):
    subscription_id: uuid.UUID
    amount_minor: int = Field(gt=0)


class MemberPaymentCreate(StrictModel):
    member_id: uuid.UUID
    amount_minor: int = Field(gt=0, le=10_000_000_00)
    method: Method
    paid_at: datetime | None = None
    reference: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[AllocationBody] | None = Field(default=None, max_length=20)


class VoidBody(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


async def _payment_out(s: AsyncSession, gym_id: uuid.UUID, payment: Payment) -> PaymentOut:
    allocs = list(
        await s.scalars(
            select(PaymentAllocation).where(
                PaymentAllocation.gym_id == gym_id, PaymentAllocation.payment_id == payment.id
            )
        )
    )
    member = await s.get(Member, payment.member_id)
    return PaymentOut.of(
        payment,
        allocs,
        member.full_name if member else None,
        member.member_code if member else None,
    )


def _scoped_payments(ctx: RequestContext) -> list[object]:
    conds: list[object] = [Payment.gym_id == ctx.tenant_id]
    if ctx.branch_scope is not None:
        conds.append(
            Payment.member_id.in_(
                select(Member.id).where(
                    Member.gym_id == ctx.tenant_id,
                    (Member.home_branch_id.is_(None))
                    | (Member.home_branch_id.in_(ctx.branch_scope)),
                )
            )
        )
    return conds


@router.get("", response_model=Page[PaymentOut])
async def list_payments(
    ctx: Reader,
    res: Res,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
    method: Method | None = None,
    member_id: uuid.UUID | None = None,
    status_filter: Annotated[Literal["recorded", "void"] | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[PaymentOut]:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        gym = await s.get_one(Gym, ctx.tenant_id)
        conds = _scoped_payments(ctx)
        if from_date:
            conds.append(Payment.paid_at >= local_day_bounds(from_date, gym.timezone)[0])
        if to_date:
            conds.append(Payment.paid_at < local_day_bounds(to_date, gym.timezone)[1])
        if method:
            conds.append(Payment.method == method)
        if member_id:
            conds.append(Payment.member_id == member_id)
        if status_filter:
            conds.append(Payment.status == status_filter)
        where = and_(*conds)  # type: ignore[arg-type]
        total = int(await s.scalar(select(func.count()).select_from(Payment).where(where)) or 0)
        rows = list(
            (
                await s.execute(
                    select(Payment, Member.first_name, Member.last_name, Member.member_code)
                    .join(
                        Member,
                        and_(Member.id == Payment.member_id, Member.gym_id == Payment.gym_id),
                    )
                    .where(where)
                    .order_by(Payment.paid_at.desc(), Payment.id.desc())
                    .limit(page_size)
                    .offset((page - 1) * page_size)
                )
            )
            .tuples()
            .all()
        )
        allocs: dict[uuid.UUID, list[PaymentAllocation]] = {}
        if rows:
            for a in await s.scalars(
                select(PaymentAllocation).where(
                    PaymentAllocation.gym_id == ctx.tenant_id,
                    PaymentAllocation.payment_id.in_([p.id for p, *_ in rows]),
                )
            ):
                allocs.setdefault(a.payment_id, []).append(a)
        items = [
            PaymentOut.of(p, allocs.get(p.id, []), f"{fn} {ln or ''}".strip(), code)
            for p, fn, ln, code in rows
        ]
    return Page(items=items, page=page, page_size=page_size, total=total)


@router.post("", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
async def record_payment(
    body: MemberPaymentCreate,
    ctx: Recorder,
    res: Res,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> PaymentOut:
    if not idempotency_key or not 8 <= len(idempotency_key) <= 128:
        raise ValidationFailedError(
            "Send an Idempotency-Key header (8-128 characters)", field="Idempotency-Key"
        )
    payment = await PaymentService(res).record(
        ctx,
        member_id=body.member_id,
        amount_minor=body.amount_minor,
        method=body.method,
        paid_at=body.paid_at,
        reference=body.reference,
        notes=body.notes,
        allocations=[AllocationIn(a.subscription_id, a.amount_minor) for a in body.allocations]
        if body.allocations
        else None,
        idempotency_key=idempotency_key,
    )
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        return await _payment_out(s, ctx.tenant_id, payment)


@router.post("/{payment_id}/void", response_model=PaymentOut)
async def void_payment(payment_id: uuid.UUID, body: VoidBody, ctx: Voider, res: Res) -> PaymentOut:
    payment = await PaymentService(res).void(ctx, payment_id, body.reason)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        return await _payment_out(s, ctx.tenant_id, payment)


async def receipt_pdf(
    res: Resources, gym_id: uuid.UUID, payment_id: uuid.UUID, member_id: uuid.UUID | None
) -> Response:
    """PDF for one payment. ``member_id`` restricts it to that member (member self-service)."""
    async with res.db.tenant_transaction(gym_id) as s:
        q = select(Payment).where(Payment.id == payment_id, Payment.gym_id == gym_id)
        if member_id is not None:
            q = q.where(Payment.member_id == member_id)
        payment = await s.scalar(q)
        if payment is None:
            raise NotFoundError("Payment not found")
        gym = await s.get_one(Gym, gym_id)
        member = await s.get_one(Member, payment.member_id)
        lines = [
            (f"{plan} ({start.strftime('%d %b %Y')} to {end.strftime('%d %b %Y')})", amount)
            for plan, start, end, amount in (
                await s.execute(
                    select(
                        MemberSubscription.plan_name,
                        MemberSubscription.start_date,
                        MemberSubscription.end_date,
                        PaymentAllocation.amount_minor,
                    )
                    .join(
                        MemberSubscription,
                        and_(
                            MemberSubscription.id == PaymentAllocation.subscription_id,
                            MemberSubscription.gym_id == gym_id,
                        ),
                    )
                    .where(
                        PaymentAllocation.gym_id == gym_id,
                        PaymentAllocation.payment_id == payment.id,
                    )
                )
            )
            .tuples()
            .all()
        ]
        pdf = render_receipt(
            ReceiptData(
                gym_name=gym.name,
                gym_legal_name=gym.legal_name,
                gym_contact=" · ".join(x for x in (gym.contact_phone, gym.contact_email) if x)
                or None,
                timezone=gym.timezone,
                receipt_no=payment.receipt_no,
                paid_at=payment.paid_at,
                member_name=member.full_name,
                member_code=member.member_code,
                method=payment.method,
                reference=payment.reference,
                currency=payment.currency,
                amount_minor=payment.amount_minor,
                lines=lines,
                voided=payment.status == "void",
            )
        )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{payment.receipt_no}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get(
    "/{payment_id}/receipt",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "PDF receipt"}},
)
async def payment_receipt(payment_id: uuid.UUID, ctx: Reader, res: Res) -> Response:
    if ctx.branch_scope is not None:
        async with res.db.tenant_transaction(ctx.tenant_id) as s:
            visible = await s.scalar(
                select(Payment.id).where(
                    Payment.id == payment_id,
                    and_(*_scoped_payments(ctx)),  # type: ignore[arg-type]
                )
            )
        if visible is None:
            raise NotFoundError("Payment not found")
    return await receipt_pdf(res, ctx.tenant_id, payment_id, None)


# --- reports -------------------------------------------------------------------------------


async def _range(
    res: Resources, ctx: RequestContext, start: date | None, end: date | None
) -> tuple[date, date]:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        today = local_today((await s.get_one(Gym, ctx.tenant_id)).timezone)
    end = end or today
    start = start or end.replace(day=1)
    if start > end:
        raise ValidationFailedError("'from' must be on or before 'to'", field="from")
    if (end - start) > timedelta(days=366):
        raise ValidationFailedError("Choose a range of at most one year", field="from")
    return start, end


class DayAmount(BaseModel):
    date: date
    amount_minor: int


class PaymentsReportOut(BaseModel):
    from_date: date
    to_date: date
    currency: str
    collected_minor: int
    payments: int
    voided_minor: int
    voided: int
    by_method: dict[str, int]
    by_day: list[DayAmount]


class PlanSales(BaseModel):
    plan_name: str
    count: int
    booked_minor: int


class MembershipsReportOut(BaseModel):
    from_date: date
    to_date: date
    sold: int
    renewals: int
    booked_minor: int
    discounts_minor: int
    cancelled: int
    ended: int
    active_now: int
    expiring_7_days: int
    expiring_30_days: int
    outstanding_minor: int
    by_plan: list[PlanSales]


@reports_router.get("/payments", response_model=PaymentsReportOut)
async def report_payments(
    ctx: ReportReader,
    res: Res,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
) -> PaymentsReportOut:
    start, end = await _range(res, ctx, from_date, to_date)
    r = await payments_report(res, ctx.tenant_id, start, end)
    data = asdict(r)
    data["by_day"] = [DayAmount(date=d, amount_minor=a) for d, a in r.by_day]
    return PaymentsReportOut(from_date=start, to_date=end, **data)


@reports_router.get("/memberships", response_model=MembershipsReportOut)
async def report_memberships(
    ctx: ReportReader,
    res: Res,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
) -> MembershipsReportOut:
    start, end = await _range(res, ctx, from_date, to_date)
    r = await memberships_report(res, ctx.tenant_id, start, end)
    data = asdict(r)
    data["by_plan"] = [PlanSales(plan_name=n, count=c, booked_minor=b) for n, c, b in r.by_plan]
    return MembershipsReportOut(from_date=start, to_date=end, **data)
