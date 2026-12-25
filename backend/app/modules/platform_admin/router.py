"""/platform endpoints. Every route requires a platform-scope token (``platform_admin`` guard)."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.identifiers import normalize_phone
from app.core.resources import Resources, get_resources
from app.integrations.email.base import send_safely
from app.modules.auth.router import _token_response
from app.modules.auth.schemas import TokenResponse
from app.modules.gyms.branding import clear_logo, logo_url, store_logo
from app.modules.invitations.models import Invitation
from app.modules.platform_admin.service import GymSummary, PlatformService
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import GymSettings, GymSettingsPatch, TimeZone, load_settings
from app.schemas import Page, StrictModel
from app.security.context import RequestContext, platform_admin

router = APIRouter(tags=["platform"])
Admin = Annotated[RequestContext, Depends(platform_admin)]
Res = Annotated[Resources, Depends(get_resources)]

GymStatusLiteral = Literal["trial", "active", "past_due", "suspended", "expired", "closed"]
# Lowercase letters and digits, words joined by single "-" or "_" (no spaces or other symbols).
SLUG = r"^[a-z0-9]+([_-][a-z0-9]+)*$"


def _phone(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    normalized = normalize_phone(v)
    if normalized is None:
        raise ValueError("Enter a valid phone number")
    return normalized


# --- schemas -------------------------------------------------------------------------------


class OwnerIn(StrictModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=1, max_length=20)

    @field_validator("phone")
    @classmethod
    def _owner_phone(cls, v: str) -> str:
        normalized = _phone(v)
        if normalized is None:
            raise ValueError("Enter the owner's phone number")
        return normalized


class GymCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str | None = Field(default=None, min_length=2, max_length=63, pattern=SLUG)
    legal_name: str = Field(min_length=2, max_length=200)
    timezone: TimeZone = "Asia/Kolkata"
    country: str = Field(default="IN", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    contact_name: str = Field(min_length=1, max_length=120)
    contact_email: EmailStr
    contact_phone: str = Field(min_length=1, max_length=20)
    owner: OwnerIn
    plan_id: uuid.UUID = Field(description="SaaS plan to subscribe to")
    price_id: uuid.UUID | None = None
    start_trial: bool = True

    @field_validator("contact_phone")
    @classmethod
    def _contact_phone(cls, v: str) -> str:
        normalized = _phone(v)
        if normalized is None:
            raise ValueError("Enter the contact phone number")
        return normalized

    @field_validator("name", "legal_name", "contact_name")
    @classmethod
    def _trimmed(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("This field is required")
        return v


class GymUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    slug: str | None = Field(default=None, min_length=2, max_length=63, pattern=SLUG)
    legal_name: str | None = Field(default=None, max_length=200)
    timezone: TimeZone | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    contact_name: str | None = Field(default=None, max_length=120)
    contact_email: EmailStr | None = None
    contact_phone: str | None = None
    brand_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    settings: GymSettingsPatch | None = None

    @field_validator("contact_phone")
    @classmethod
    def _contact_phone(cls, v: str | None) -> str | None:
        return _phone(v)

    @field_validator("brand_color")
    @classmethod
    def _brand_color(cls, v: str | None) -> str | None:
        return v.lower() if v else None


class StatusChange(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class SupportStart(StrictModel):
    reason: str = Field(min_length=10, max_length=500, description="Why access is needed (audited)")
    mode: Literal["read", "write"] = "read"
    minutes: int = Field(default=30, ge=5, le=60)


class GymOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    legal_name: str | None
    status: GymStatusLiteral
    status_reason: str | None
    status_changed_at: datetime | None
    timezone: str
    country: str
    currency: str
    contact_name: str | None = None
    contact_email: str | None
    contact_phone: str | None
    created_at: datetime
    owner_name: str | None
    owner_email: str | None
    member_count: int
    staff_count: int
    trainer_count: int
    branch_count: int
    plan_name: str | None
    subscription_status: str | None
    plan_started_at: datetime | None = None
    plan_ends_at: datetime | None = None
    online_users: int = Field(
        default=0, description="Owners/staff signed in and active in the last 20 minutes"
    )


def _gym_out(s: GymSummary) -> GymOut:
    g = s.gym
    return GymOut(
        id=g.id,
        name=g.name,
        slug=g.slug,
        legal_name=g.legal_name,
        status=g.status,
        status_reason=g.status_reason,
        status_changed_at=g.status_changed_at,
        timezone=g.timezone,
        country=g.country,
        currency=g.currency,
        contact_name=g.contact_name,
        contact_email=g.contact_email,
        contact_phone=g.contact_phone,
        created_at=g.created_at,
        owner_name=s.owner_name,
        owner_email=s.owner_email,
        member_count=s.members,
        staff_count=s.staff,
        trainer_count=s.trainers,
        branch_count=s.branches,
        plan_name=s.plan_name,
        subscription_status=s.subscription_status,
        plan_started_at=s.plan_started_at,
        plan_ends_at=s.plan_ends_at,
        online_users=s.online_users,
    )


class BranchBrief(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    city: str | None
    status: str


class OwnerOut(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str | None
    status: str
    last_login_at: datetime | None


class InvitationBrief(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None = None
    expires_at: datetime
    created_at: datetime


class PlatformSupportSessionOut(BaseModel):
    id: uuid.UUID
    admin_name: str
    reason: str
    mode: str
    created_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    end_reason: str | None


class GymDetailOut(GymOut):
    brand_color: str | None = None
    logo_url: str | None = None
    settings: GymSettings
    branches: list[BranchBrief]
    owners: list[OwnerOut]
    pending_owner_invitations: list[InvitationBrief]
    support_sessions: list[PlatformSupportSessionOut]


class OnboardOut(BaseModel):
    gym: GymOut
    owner_invitation: InvitationBrief


class MonthCount(BaseModel):
    month: str
    count: int


class RecentGym(BaseModel):
    id: uuid.UUID
    name: str
    status: GymStatusLiteral
    created_at: datetime


class DashboardOut(BaseModel):
    gyms_total: int
    gyms_by_status: dict[str, int]
    gyms_new_30d: int
    users_total: int
    members_active: int
    staff_active: int
    trainers_active: int
    active_support_sessions: int
    signups_by_month: list[MonthCount]
    recent_gyms: list[RecentGym]


class PlatformActivityOut(BaseModel):
    id: uuid.UUID
    action: str
    gym_id: uuid.UUID | None
    gym_name: str | None
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    changes: dict[str, Any] | None
    support_session_id: uuid.UUID | None
    ip: str | None
    created_at: datetime


def _inv(i: Invitation) -> InvitationBrief:
    return InvitationBrief(
        id=i.id,
        email=i.email,
        full_name=i.full_name,
        phone=i.phone,
        expires_at=i.expires_at,
        created_at=i.created_at,
    )


def _new_gym_summary(g: Gym) -> GymSummary:
    return GymSummary(g, None, None, 0, 0, 0, 1)


# --- routes --------------------------------------------------------------------------------


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(_: Admin, res: Res) -> DashboardOut:
    d = await PlatformService(res).dashboard()
    return DashboardOut(
        gyms_total=d.gyms_total,
        gyms_by_status=d.gyms_by_status,
        gyms_new_30d=d.gyms_new_30d,
        users_total=d.users_total,
        members_active=d.members_active,
        staff_active=d.staff_active,
        trainers_active=d.trainers_active,
        active_support_sessions=d.active_support_sessions,
        signups_by_month=[MonthCount(month=m, count=c) for m, c in d.signups_by_month],
        recent_gyms=[
            RecentGym(id=g.id, name=g.name, status=g.status, created_at=g.created_at)
            for g in d.recent_gyms
        ],
    )


@router.get("/gyms", response_model=Page[GymOut])
async def list_gyms(
    _: Admin,
    res: Res,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    status_filter: Annotated[GymStatusLiteral | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    sort: Annotated[
        Literal[
            "created_at", "name", "status", "owner", "plan", "plan_ends_at", "members", "online"
        ],
        Query(),
    ] = "created_at",
    order: Annotated[Literal["asc", "desc"], Query()] = "desc",
) -> Page[GymOut]:
    rows, total = await PlatformService(res).list_gyms(
        q=q, status=status_filter, page=page, page_size=page_size, sort=sort, order=order
    )
    return Page(items=[_gym_out(r) for r in rows], page=page, page_size=page_size, total=total)


class SlugCheckOut(BaseModel):
    slug: str
    available: bool
    message: str


@router.get("/gyms/slug-check", response_model=SlugCheckOut)
async def check_slug(
    _: Admin,
    res: Res,
    slug: Annotated[str, Query(min_length=1, max_length=63)],
    exclude_gym_id: uuid.UUID | None = None,
) -> SlugCheckOut:
    """Whether a web address is valid and free (for the registration and edit forms)."""
    slug = slug.strip()
    if len(slug) < 2 or not re.fullmatch(SLUG, slug):
        return SlugCheckOut(
            slug=slug,
            available=False,
            message="Use lowercase letters, numbers, and single - or _ between words",
        )
    taken = await PlatformService(res).slug_taken(slug, exclude_gym_id=exclude_gym_id)
    return SlugCheckOut(
        slug=slug,
        available=not taken,
        message="This web address is taken. Choose another." if taken else "Available",
    )


@router.post("/gyms", response_model=OnboardOut, status_code=status.HTTP_201_CREATED)
async def create_gym(
    body: GymCreate, ctx: Admin, res: Res, background: BackgroundTasks
) -> OnboardOut:
    gym, inv, mail = await PlatformService(res).onboard_gym(
        ctx,
        name=body.name,
        slug=body.slug,
        timezone=body.timezone,
        country=body.country,
        currency=body.currency,
        legal_name=body.legal_name,
        contact_name=body.contact_name,
        contact_email=str(body.contact_email).lower(),
        contact_phone=body.contact_phone,
        owner_name=body.owner.full_name,
        owner_email=str(body.owner.email).lower(),
        owner_phone=body.owner.phone,
        plan_id=body.plan_id,
        price_id=body.price_id,
        start_trial=body.start_trial,
    )
    background.add_task(send_safely, res.email, mail)
    return OnboardOut(gym=_gym_out(_new_gym_summary(gym)), owner_invitation=_inv(inv))


@router.get("/gyms/{gym_id}", response_model=GymDetailOut)
async def get_gym(gym_id: uuid.UUID, _: Admin, res: Res) -> GymDetailOut:
    d = await PlatformService(res).get_gym(gym_id)
    base = _gym_out(d.summary)
    return GymDetailOut(
        **base.model_dump(),
        brand_color=d.summary.gym.brand_color,
        logo_url=logo_url(d.summary.gym),
        settings=load_settings(d.summary.gym.settings),
        branches=[
            BranchBrief(id=b.id, name=b.name, code=b.code, city=b.city, status=b.status)
            for b in d.branches
        ],
        owners=[
            OwnerOut(
                user_id=u.id,
                full_name=u.full_name,
                email=u.email,
                status=gu.status,
                last_login_at=gu.last_login_at,
            )
            for u, gu in d.owners
        ],
        pending_owner_invitations=[_inv(i) for i in d.pending_owner_invitations],
        support_sessions=[
            PlatformSupportSessionOut(
                id=sup.id,
                admin_name=name,
                reason=sup.reason,
                mode=sup.mode,
                created_at=sup.created_at,
                expires_at=sup.expires_at,
                ended_at=sup.ended_at,
                end_reason=sup.end_reason,
            )
            for sup, name in d.support_sessions
        ],
    )


@router.patch("/gyms/{gym_id}", response_model=GymDetailOut)
async def update_gym(gym_id: uuid.UUID, body: GymUpdate, ctx: Admin, res: Res) -> GymDetailOut:
    changes = body.model_dump(exclude_unset=True, exclude={"settings"})
    if changes.get("contact_email"):
        changes["contact_email"] = str(changes["contact_email"]).lower()
    if body.settings is not None:
        changes["settings"] = body.settings
    await PlatformService(res).update_gym(ctx, gym_id, changes)
    return await get_gym(gym_id, ctx, res)


LOGO_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            t: {"schema": {"type": "string", "format": "binary"}}
            for t in ("image/png", "image/jpeg", "image/webp")
        },
    }
}


@router.put("/gyms/{gym_id}/logo", response_model=GymDetailOut, openapi_extra=LOGO_BODY)
async def upload_gym_logo(
    gym_id: uuid.UUID, request: Request, ctx: Admin, res: Res
) -> GymDetailOut:
    """Upload the gym's logo: the raw image as the body (PNG, JPEG or WebP, up to 2 MB)."""
    data = await request.body()
    await store_logo(
        res,
        gym_id=gym_id,
        data=data,
        content_type=request.headers.get("content-type", ""),
        actor_user_id=ctx.user_id,
        ip=ctx.ip,
    )
    return await get_gym(gym_id, ctx, res)


@router.delete("/gyms/{gym_id}/logo", response_model=GymDetailOut)
async def remove_gym_logo(gym_id: uuid.UUID, ctx: Admin, res: Res) -> GymDetailOut:
    await clear_logo(res, gym_id=gym_id, actor_user_id=ctx.user_id, ip=ctx.ip)
    return await get_gym(gym_id, ctx, res)


@router.post("/gyms/{gym_id}/suspend", response_model=GymDetailOut)
async def suspend_gym(gym_id: uuid.UUID, body: StatusChange, ctx: Admin, res: Res) -> GymDetailOut:
    await PlatformService(res).set_status(ctx, gym_id, suspend=True, reason=body.reason)
    return await get_gym(gym_id, ctx, res)


@router.post("/gyms/{gym_id}/reactivate", response_model=GymDetailOut)
async def reactivate_gym(
    gym_id: uuid.UUID, body: StatusChange, ctx: Admin, res: Res
) -> GymDetailOut:
    await PlatformService(res).set_status(ctx, gym_id, suspend=False, reason=body.reason)
    return await get_gym(gym_id, ctx, res)


@router.post(
    "/gyms/{gym_id}/owner-invitations",
    response_model=InvitationBrief,
    status_code=status.HTTP_201_CREATED,
)
async def invite_owner(
    gym_id: uuid.UUID, body: OwnerIn, ctx: Admin, res: Res, background: BackgroundTasks
) -> InvitationBrief:
    inv, mail = await PlatformService(res).invite_owner(
        ctx, gym_id, email=str(body.email).lower(), full_name=body.full_name, phone=body.phone
    )
    background.add_task(send_safely, res.email, mail)
    return _inv(inv)


class ResendInvitation(StrictModel):
    email: EmailStr | None = Field(
        default=None, description="Send to this address instead (if the old one isn't reachable)"
    )


@router.post(
    "/gyms/{gym_id}/owner-invitations/{invitation_id}/resend",
    response_model=InvitationBrief,
    status_code=status.HTTP_201_CREATED,
)
async def resend_owner_invitation(
    gym_id: uuid.UUID,
    invitation_id: uuid.UUID,
    body: ResendInvitation,
    ctx: Admin,
    res: Res,
    background: BackgroundTasks,
) -> InvitationBrief:
    inv, mail = await PlatformService(res).resend_owner_invitation(
        ctx, gym_id, invitation_id, email=str(body.email) if body.email else None
    )
    background.add_task(send_safely, res.email, mail)
    return _inv(inv)


@router.post("/gyms/{gym_id}/support-session", response_model=TokenResponse)
async def start_support_session(
    gym_id: uuid.UUID, body: SupportStart, ctx: Admin, response: Response, res: Res
) -> TokenResponse:
    bundle = await PlatformService(res).start_support(
        ctx, gym_id, reason=body.reason, mode=body.mode, minutes=body.minutes
    )
    return _token_response(response, res, bundle)


@router.get("/activity", response_model=Page[PlatformActivityOut])
async def activity(
    _: Admin,
    res: Res,
    gym_id: uuid.UUID | None = None,
    platform_only: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[PlatformActivityOut]:
    rows, total = await PlatformService(res).activity(
        gym_id=gym_id, page=page, page_size=page_size, platform_only=platform_only
    )
    return Page(
        items=[
            PlatformActivityOut(
                id=r.log.id,
                action=r.log.action,
                gym_id=r.log.gym_id,
                gym_name=r.gym_name,
                actor_user_id=r.log.actor_user_id,
                actor_name=r.actor_name,
                entity_type=r.log.entity_type,
                entity_id=r.log.entity_id,
                changes=r.log.changes,
                support_session_id=r.log.support_session_id,
                ip=r.log.ip,
                created_at=r.log.created_at,
            )
            for r in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
    )
