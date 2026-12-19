"""Gym-side view of the tenant: profile (name, branding, locale) and settings.
Full profile editing (name, contact, timings) is Phase 5; Phase 3 adds logo + settings."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select

from app.core.identifiers import normalize_phone
from app.core.resources import Resources, get_resources
from app.modules.analytics.rollup import schedule_rebuild
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.files.models import FilePurpose, StoredFile
from app.modules.files.service import FileService
from app.modules.gyms.dashboard import build_dashboard
from app.modules.gyms.permissions import DASHBOARD_READ, GYM_MANAGE
from app.modules.platform_admin.models import SupportSession
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import (
    GymSettings,
    GymSettingsPatch,
    TimeZone,
    apply_patch,
    load_settings,
)
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission, tenant_user

router = APIRouter(tags=["gym"])
Res = Annotated[Resources, Depends(get_resources)]
Manager = Annotated[RequestContext, Depends(require_permission(GYM_MANAGE))]


class GymProfileOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    legal_name: str | None
    status: str
    timezone: str
    country: str
    currency: str
    contact_email: str | None
    contact_phone: str | None
    logo_file_id: uuid.UUID | None
    logo_url: str | None
    about: str | None
    website: str | None
    brand_color: str | None
    settings: GymSettings


class LogoUpdate(StrictModel):
    file_id: uuid.UUID | None


async def _profile(res: Resources, ctx: RequestContext) -> GymProfileOut:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        gym = await s.get_one(Gym, ctx.tenant_id)
        logo = await s.get(StoredFile, gym.logo_file_id) if gym.logo_file_id else None
    return GymProfileOut(
        id=gym.id,
        name=gym.name,
        slug=gym.slug,
        legal_name=gym.legal_name,
        status=gym.status,
        timezone=gym.timezone,
        country=gym.country,
        currency=gym.currency,
        contact_email=gym.contact_email,
        contact_phone=gym.contact_phone,
        logo_file_id=gym.logo_file_id,
        about=gym.about,
        website=gym.website,
        brand_color=gym.brand_color,
        logo_url=FileService(res).url_for(logo) if logo and logo.status == "ready" else None,
        settings=load_settings(gym.settings),
    )


@router.get("/profile", response_model=GymProfileOut)
async def get_profile(
    ctx: Annotated[RequestContext, Depends(tenant_user)], res: Res
) -> GymProfileOut:
    return await _profile(res, ctx)


@router.put("/profile/logo", response_model=GymProfileOut)
async def set_logo(body: LogoUpdate, ctx: Manager, res: Res) -> GymProfileOut:
    if body.file_id is not None:
        await FileService(res).require_ready(ctx, body.file_id, FilePurpose.GYM_LOGO)
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        gym = await s.get_one(Gym, ctx.tenant_id, with_for_update=True)
        gym.logo_file_id = body.file_id
        await audit.record(
            s,
            "gym.logo_updated",
            gym_id=gym.id,
            actor_user_id=ctx.user_id,
            entity_type="gym",
            entity_id=gym.id,
            changes={"logo_file_id": str(body.file_id) if body.file_id else None},
            ip=ctx.ip,
        )
    return await _profile(res, ctx)


@router.get("/settings", response_model=GymSettings)
async def get_settings(ctx: Manager, res: Res) -> GymSettings:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        gym = await s.get_one(Gym, ctx.tenant_id)
        return load_settings(gym.settings)


@router.patch("/settings", response_model=GymSettings)
async def update_settings(body: GymSettingsPatch, ctx: Manager, res: Res) -> GymSettings:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        gym = await s.get_one(Gym, ctx.tenant_id, with_for_update=True)
        before = load_settings(gym.settings).attendance_assumed_visit_minutes
        gym.settings = apply_patch(gym.settings, body)
        after = load_settings(gym.settings)
        await audit.record(
            s,
            "gym.settings_updated",
            gym_id=gym.id,
            actor_user_id=ctx.user_id,
            entity_type="gym",
            entity_id=gym.id,
            changes=body.model_dump(exclude_none=True),
            ip=ctx.ip,
        )
    if after.attendance_assumed_visit_minutes != before:
        await schedule_rebuild(ctx.tenant_id)
    return after


class ProfileUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    legal_name: str | None = Field(default=None, max_length=200)
    timezone: TimeZone | None = None
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=20)
    about: str | None = Field(default=None, max_length=1000)
    website: str | None = Field(default=None, max_length=200, pattern=r"^https://[^\s]+$")
    brand_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if not v:
            return None
        normalized = normalize_phone(v)
        if normalized is None:
            raise ValueError("Enter a valid phone number")
        return normalized


# Fields an owner may clear by sending null (name and timezone are required).
_NULLABLE = {"legal_name", "contact_email", "contact_phone", "about", "website", "brand_color"}


@router.patch("/profile", response_model=GymProfileOut)
async def update_profile(body: ProfileUpdate, ctx: Manager, res: Res) -> GymProfileOut:
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k in _NULLABLE
    }
    if changes.get("contact_email"):
        changes["contact_email"] = str(changes["contact_email"]).lower()
    if changes.get("brand_color"):
        changes["brand_color"] = changes["brand_color"].lower()
    tz_changed = False
    if changes:
        async with res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id, with_for_update=True)
            tz_changed = "timezone" in changes and changes["timezone"] != gym.timezone
            for key, value in changes.items():
                setattr(gym, key, value)
            await audit.record(
                s,
                "gym.profile_updated",
                gym_id=gym.id,
                actor_user_id=ctx.user_id,
                entity_type="gym",
                entity_id=gym.id,
                changes={k: (str(v) if v is not None else None) for k, v in changes.items()},
                ip=ctx.ip,
            )
    if tz_changed:
        await schedule_rebuild(ctx.tenant_id)
    return await _profile(res, ctx)


class GymSupportAccessOut(BaseModel):
    id: uuid.UUID
    admin_name: str
    reason: str
    mode: str
    created_at: datetime
    expires_at: datetime
    ended_at: datetime | None


@router.get("/support-sessions", response_model=list[GymSupportAccessOut])
async def support_sessions(ctx: Manager, res: Res) -> list[GymSupportAccessOut]:
    """Every platform support access to this gym, so owners can see who looked and why."""
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        rows = await s.execute(
            select(SupportSession, User.full_name)
            .join(User, User.id == SupportSession.admin_user_id)
            .where(SupportSession.gym_id == ctx.tenant_id)
            .order_by(SupportSession.created_at.desc())
            .limit(50)
        )
        return [
            GymSupportAccessOut(
                id=sup.id,
                admin_name=f"FitnessOS support ({name.split()[0]})",
                reason=sup.reason,
                mode=sup.mode,
                created_at=sup.created_at,
                expires_at=sup.expires_at,
                ended_at=sup.ended_at,
            )
            for sup, name in rows.tuples().all()
        ]


class DashboardCountsOut(BaseModel):
    members_with_app: int
    owners: int
    staff: int
    trainers: int
    branches: int
    pending_invitations: int
    joined_last_30_days: int


class DashboardPlanOut(BaseModel):
    name: str
    status: str
    trial_ends_at: datetime | None
    current_period_end: datetime | None


class DashboardLimitOut(BaseModel):
    key: str
    used: int
    limit: int | None


class DashboardSetupStepOut(BaseModel):
    key: str
    title: str
    done: bool
    href: str


class DashboardActivityOut(BaseModel):
    id: uuid.UUID
    action: str
    created_at: datetime
    actor_name: str | None


class DashboardUpcomingOut(BaseModel):
    key: str
    title: str
    phase: int
    status: Literal["unavailable"]


class DashboardMembersOut(BaseModel):
    total: int
    active: int
    frozen: int
    grace: int
    expired: int
    without_membership: int
    expiring_7_days: int
    sold_this_month: int
    renewals_this_month: int


class DashboardRevenueOut(BaseModel):
    currency: str
    today_minor: int
    month_minor: int
    outstanding_minor: int


class GymDashboardOut(BaseModel):
    gym_name: str
    timezone: str
    counts: DashboardCountsOut
    plan: DashboardPlanOut | None
    limits: list[DashboardLimitOut]
    setup: list[DashboardSetupStepOut]
    recent_activity: list[DashboardActivityOut] | None = Field(
        description="null when the plan has no activity log or the user can't read it"
    )
    upcoming: list[DashboardUpcomingOut]
    members: DashboardMembersOut | None
    revenue: DashboardRevenueOut | None = Field(description="null without payments.read")


@router.get("/dashboard", response_model=GymDashboardOut)
async def dashboard(
    ctx: Annotated[RequestContext, Depends(require_permission(DASHBOARD_READ))], res: Res
) -> GymDashboardOut:
    d = await build_dashboard(res, ctx)
    out = GymDashboardOut.model_validate(
        {**d.__dict__, "members": d.members or None}, from_attributes=False
    )
    return out
