import contextlib
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, status
from pydantic import BaseModel, EmailStr, Field
from redis.exceptions import RedisError

from app.core.errors import ValidationFailedError
from app.core.resources import Resources, get_resources
from app.integrations.email.base import send_safely
from app.modules.members.permissions import (
    MEMBERS_CREATE,
    MEMBERS_DELETE,
    MEMBERS_INVITE,
    MEMBERS_READ,
    MEMBERS_UPDATE,
)
from app.modules.members.schemas import (
    MemberCreate,
    MemberDetailOut,
    MemberListItem,
    MemberStatusLiteral,
    MemberUpdate,
    NoteOut,
)
from app.modules.members.service import MemberService
from app.modules.memberships.permissions import MEMBERSHIPS_SELL
from app.modules.memberships.service import MembershipService
from app.schemas import Page, StrictModel
from app.security.context import RequestContext, require_permission

router = APIRouter(tags=["members"])
Res = Annotated[Resources, Depends(get_resources)]


Reader = Annotated[RequestContext, Depends(require_permission(MEMBERS_READ))]
Creator = Annotated[RequestContext, Depends(require_permission(MEMBERS_CREATE))]
Updater = Annotated[RequestContext, Depends(require_permission(MEMBERS_UPDATE))]
Deleter = Annotated[RequestContext, Depends(require_permission(MEMBERS_DELETE))]
Inviter = Annotated[RequestContext, Depends(require_permission(MEMBERS_INVITE))]
Seller = Annotated[RequestContext, Depends(require_permission(MEMBERSHIPS_SELL))]


@router.get("", response_model=Page[MemberListItem])
async def list_members(
    ctx: Reader,
    res: Res,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    status_filter: Annotated[MemberStatusLiteral | None, Query(alias="status")] = None,
    branch_id: uuid.UUID | None = None,
    expiring_within_days: Annotated[int | None, Query(ge=0, le=90)] = None,
    with_balance: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[MemberListItem]:
    rows, total = await MemberService(res).list_members(
        ctx,
        q=q,
        status=status_filter,
        branch_id=branch_id,
        expiring_within_days=expiring_within_days,
        with_balance=with_balance,
        page=page,
        page_size=page_size,
    )
    return Page(
        items=[MemberListItem.of(r) for r in rows], page=page, page_size=page_size, total=total
    )


async def _detail(res: Resources, ctx: RequestContext, member_id: uuid.UUID) -> MemberDetailOut:
    return MemberDetailOut.of(await MemberService(res).detail(ctx, member_id))


@router.post("", response_model=MemberDetailOut, status_code=status.HTTP_201_CREATED)
async def create_member(body: MemberCreate, ctx: Creator, res: Res) -> MemberDetailOut:
    data = body.model_dump(exclude={"allow_duplicate_phone"})
    if data.get("email"):
        data["email"] = str(data["email"]).lower()
    member = await MemberService(res).create(
        ctx, data, allow_duplicate_phone=body.allow_duplicate_phone
    )
    return await _detail(res, ctx, member.id)


@router.get("/{member_id}", response_model=MemberDetailOut)
async def get_member(member_id: uuid.UUID, ctx: Reader, res: Res) -> MemberDetailOut:
    return await _detail(res, ctx, member_id)


@router.patch("/{member_id}", response_model=MemberDetailOut)
async def update_member(
    member_id: uuid.UUID, body: MemberUpdate, ctx: Updater, res: Res
) -> MemberDetailOut:
    changes = body.model_dump(exclude_unset=True, exclude={"allow_duplicate_phone"})
    if changes.get("first_name") is None:
        changes.pop("first_name", None)
    if changes.get("email"):
        changes["email"] = str(changes["email"]).lower()
    await MemberService(res).update(
        ctx, member_id, changes, allow_duplicate_phone=body.allow_duplicate_phone
    )
    return await _detail(res, ctx, member_id)


@router.delete("/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_member(member_id: uuid.UUID, ctx: Deleter, res: Res) -> None:
    await MemberService(res).archive(ctx, member_id)


class NoteCreate(StrictModel):
    body: str = Field(min_length=1, max_length=2000)
    visibility: Literal["staff", "trainer"] = Field(
        default="staff", description="trainer = also visible to the member's trainers"
    )


@router.post("/{member_id}/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
async def add_note(member_id: uuid.UUID, body: NoteCreate, ctx: Updater, res: Res) -> NoteOut:
    note = await MemberService(res).add_note(ctx, member_id, body.body, body.visibility)
    return NoteOut(
        id=note.id,
        body=note.body,
        visibility=body.visibility,
        author_name=None,
        created_at=note.created_at,
    )


class InviteBody(StrictModel):
    email: EmailStr | None = None


class InviteOut(BaseModel):
    email: str
    expires_at: str


@router.post("/{member_id}/invite", response_model=InviteOut, status_code=status.HTTP_201_CREATED)
async def invite_member(
    member_id: uuid.UUID, body: InviteBody, ctx: Inviter, res: Res, background: BackgroundTasks
) -> InviteOut:
    inv, mail = await MemberService(res).invite(
        ctx, member_id, str(body.email) if body.email else None
    )
    background.add_task(send_safely, res.email, mail)
    return InviteOut(email=inv.email, expires_at=inv.expires_at.isoformat())


# --- selling memberships -------------------------------------------------------------------


class SellBody(StrictModel):
    plan_id: uuid.UUID
    start_date: date | None = Field(
        default=None, description="Defaults to today, or the day after the current term"
    )
    discount_minor: int = Field(default=0, ge=0)
    discount_reason: str | None = Field(default=None, max_length=200)


class RenewBody(StrictModel):
    plan_id: uuid.UUID | None = Field(default=None, description="Defaults to the last plan")
    discount_minor: int = Field(default=0, ge=0)
    discount_reason: str | None = Field(default=None, max_length=200)


async def _idempotent(
    res: Resources, ctx: RequestContext, key: str | None, scope: str
) -> tuple[str, bool]:
    """Reserve an Idempotency-Key for 24 h. Returns (redis key, first_time)."""
    if not key or not 8 <= len(key) <= 128:
        raise ValidationFailedError(
            "Send an Idempotency-Key header (8-128 characters)", field="Idempotency-Key"
        )
    rkey = f"fos:idem:{ctx.tenant_id}:{scope}:{key}"
    try:
        first = bool(await res.redis.set(rkey, "pending", nx=True, ex=86400))
    except RedisError:
        first = True  # degrade: the overlap check still prevents double terms
    return rkey, first


@router.post(
    "/{member_id}/subscriptions",
    response_model=MemberDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def sell_membership(
    member_id: uuid.UUID, body: SellBody, ctx: Seller, res: Res
) -> MemberDetailOut:
    await MembershipService(res).sell(
        ctx,
        member_id,
        plan_id=body.plan_id,
        start_date=body.start_date,
        discount_minor=body.discount_minor,
        discount_reason=body.discount_reason,
    )
    return await _detail(res, ctx, member_id)


@router.post(
    "/{member_id}/renew", response_model=MemberDetailOut, status_code=status.HTTP_201_CREATED
)
async def renew_membership(
    member_id: uuid.UUID,
    body: RenewBody,
    ctx: Seller,
    res: Res,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> MemberDetailOut:
    rkey, first = await _idempotent(res, ctx, idempotency_key, f"renew:{member_id}")
    if first:
        try:
            await MembershipService(res).renew(
                ctx,
                member_id,
                plan_id=body.plan_id,
                discount_minor=body.discount_minor,
                discount_reason=body.discount_reason,
            )
        except Exception:
            with contextlib.suppress(RedisError):
                await res.redis.delete(rkey)
            raise
    return await _detail(res, ctx, member_id)
