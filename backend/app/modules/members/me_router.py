"""Member self-service (/me). The member record is resolved from the token's gym_users row; a
member can only ever see their own terms, payments, receipts and notifications."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.core.errors import ForbiddenError, NotFoundError
from app.core.resources import Resources, get_resources
from app.modules.members.models import Member
from app.modules.members.schemas import MemberStatusLiteral, PaymentOut, TermOut
from app.modules.members.service import MemberService
from app.modules.notifications import service as notifications
from app.modules.payments.router import receipt_pdf
from app.security.context import RequestContext, _mark, get_context

router = APIRouter(tags=["me"])
Res = Annotated[Resources, Depends(get_resources)]


async def _member_self(ctx: Annotated[RequestContext, Depends(get_context)]) -> RequestContext:
    if not ctx.is_tenant or ctx.kind != "member" or ctx.gym_user_id is None:
        raise ForbiddenError("This is for members of a gym")
    return ctx


member_self = _mark(_member_self, "self")
Self = Annotated[RequestContext, Depends(member_self)]


async def _own_member(res: Resources, ctx: RequestContext) -> Member:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        member = await s.scalar(
            select(Member).where(
                Member.gym_id == ctx.tenant_id,
                Member.gym_user_id == ctx.gym_user_id,
                Member.deleted_at.is_(None),
            )
        )
    if member is None:
        raise NotFoundError("Your member record wasn't found. Contact the gym.")
    return member


class MyMembershipOut(BaseModel):
    member_code: str
    full_name: str
    status: MemberStatusLiteral
    branch_name: str | None
    balance_minor: int
    current: TermOut | None
    upcoming: list[TermOut]
    history: list[TermOut]


@router.get("/membership", response_model=MyMembershipOut)
async def my_membership(ctx: Self, res: Res) -> MyMembershipOut:
    member = await _own_member(res, ctx)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        d = await MemberService(res).detail_in(s, ctx, member)
    terms = [TermOut.of(t, d.today) for t in d.terms]
    current = next((t for t in terms if t.status in ("active", "frozen", "grace")), None)
    return MyMembershipOut(
        member_code=member.member_code,
        full_name=member.full_name,
        status=member.status,
        branch_name=d.branch_name,
        balance_minor=sum(t.balance_minor for t in d.terms),
        current=current,
        upcoming=sorted((t for t in terms if t.status == "scheduled"), key=lambda t: t.start_date),
        history=[t for t in terms if t is not current and t.status != "scheduled"],
    )


@router.get("/payments", response_model=list[PaymentOut])
async def my_payments(ctx: Self, res: Res) -> list[PaymentOut]:
    member = await _own_member(res, ctx)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        d = await MemberService(res).detail_in(s, ctx, member)
    return [PaymentOut.of(p, a) for p, a in d.payments if p.status == "recorded"]


@router.get(
    "/payments/{payment_id}/receipt",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "PDF receipt"}},
)
async def my_receipt(payment_id: uuid.UUID, ctx: Self, res: Res) -> Response:
    member = await _own_member(res, ctx)
    return await receipt_pdf(res, ctx.tenant_id, payment_id, member.id)


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    body: str
    data: dict[str, Any] | None
    read_at: datetime | None
    created_at: datetime


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


async def _any_tenant(ctx: Annotated[RequestContext, Depends(get_context)]) -> RequestContext:
    if not ctx.is_tenant:
        raise ForbiddenError("Select a gym to continue")
    return ctx


tenant_self = _mark(_any_tenant, "self")
AnyUser = Annotated[RequestContext, Depends(tenant_self)]


@router.get("/notifications", response_model=NotificationsOut)
async def my_notifications(ctx: AnyUser, res: Res) -> NotificationsOut:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        rows, unread = await notifications.list_for_user(s, ctx.tenant_id, ctx.user_id, limit=50)
        return NotificationsOut(
            items=[NotificationOut.model_validate(n, from_attributes=True) for n in rows],
            unread=unread,
        )


@router.post("/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def read_notification(notification_id: uuid.UUID, ctx: AnyUser, res: Res) -> None:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        if not await notifications.mark_read(s, ctx.tenant_id, ctx.user_id, notification_id):
            raise NotFoundError("Notification not found or already read")


@router.post("/notifications/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def read_all(ctx: AnyUser, res: Res) -> None:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        await notifications.mark_read(s, ctx.tenant_id, ctx.user_id, None)


class MyPtSessionOut(BaseModel):
    id: uuid.UUID
    trainer_name: str | None
    branch_name: str | None
    starts_at: datetime
    ends_at: datetime
    status: str


class MyPtSessionsOut(BaseModel):
    upcoming: list[MyPtSessionOut]
    recent: list[MyPtSessionOut]


@router.get("/pt-sessions", response_model=MyPtSessionsOut)
async def my_pt_sessions(ctx: Self, res: Res) -> MyPtSessionsOut:
    """The member's personal-training sessions: upcoming, and the last 10 (Phase 17)."""
    from app.core.clock import utcnow
    from app.modules.auth.models import User
    from app.modules.tenants.models import Branch, GymUser
    from app.modules.trainers.models import TrainerSession

    member = await _own_member(res, ctx)
    now = utcnow()
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        base = (
            select(TrainerSession, User.full_name, Branch.name)
            .outerjoin(
                GymUser,
                (GymUser.id == TrainerSession.trainer_gym_user_id)
                & (GymUser.gym_id == TrainerSession.gym_id),
            )
            .outerjoin(User, User.id == GymUser.user_id)
            .outerjoin(
                Branch,
                (Branch.id == TrainerSession.branch_id) & (Branch.gym_id == TrainerSession.gym_id),
            )
            .where(TrainerSession.gym_id == ctx.tenant_id, TrainerSession.member_id == member.id)
        )
        upcoming = (
            (
                await s.execute(
                    base.where(TrainerSession.ends_at >= now, TrainerSession.status == "scheduled")
                    .order_by(TrainerSession.starts_at)
                    .limit(20)
                )
            )
            .tuples()
            .all()
        )
        up = [_pt(x, n, b) for x, n, b in upcoming]
        recent = (
            (
                await s.execute(
                    base.where(TrainerSession.ends_at < now)
                    .order_by(TrainerSession.starts_at.desc())
                    .limit(10)
                )
            )
            .tuples()
            .all()
        )
        return MyPtSessionsOut(upcoming=up, recent=[_pt(x, n, b) for x, n, b in recent])


def _pt(x: Any, trainer: str | None, branch: str | None) -> MyPtSessionOut:
    return MyPtSessionOut(
        id=x.id,
        trainer_name=trainer,
        branch_name=branch,
        starts_at=x.starts_at,
        ends_at=x.ends_at,
        status=x.status,
    )
