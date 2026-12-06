"""Gym branches. Every query is filtered by the token's gym (layer 2) and RLS (layer 3); a branch
id from another gym is simply not found → 404."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, NotFoundError
from app.core.identifiers import normalize_phone
from app.core.resources import Resources, get_resources
from app.modules.audit import service as audit
from app.modules.branches.permissions import BRANCHES_MANAGE, BRANCHES_READ
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService, enforce_limit
from app.modules.subscriptions.overview import usage_query
from app.modules.tenants.models import Branch
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission

router = APIRouter(tags=["branches"])
Res = Annotated[Resources, Depends(get_resources)]
CanRead = Annotated[RequestContext, Depends(require_permission(BRANCHES_READ))]
CanManage = Annotated[RequestContext, Depends(require_permission(BRANCHES_MANAGE))]

Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_HHMM = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


class Interval(StrictModel):
    open: str
    close: str

    @field_validator("open", "close")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("Use 24-hour HH:MM")
        return v

    @field_validator("close")
    @classmethod
    def _after_open(cls, v: str, info: Any) -> str:
        opened = info.data.get("open")
        if opened and v <= opened:
            raise ValueError("Closing time must be after opening time")
        return v


OpeningHours = dict[Day, list[Interval]]


class BranchFields(StrictModel):
    address_line1: str | None = Field(default=None, max_length=200)
    address_line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=12)
    phone: str | None = Field(default=None, max_length=20)
    opening_hours: OpeningHours | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        normalized = normalize_phone(v)
        if normalized is None:
            raise ValueError("Enter a valid phone number")
        return normalized


class BranchCreate(BranchFields):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,15}$")


class BranchUpdate(BranchFields):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: Literal["active", "inactive"] | None = None


class BranchOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    phone: str | None
    opening_hours: dict[str, list[dict[str, str]]]
    status: Literal["active", "inactive"]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, b: Branch) -> "BranchOut":
        return cls.model_validate(b, from_attributes=True)


def _hours(value: OpeningHours | None) -> dict[str, Any]:
    return {d: [i.model_dump() for i in v] for d, v in (value or {}).items()}


async def _get(s: Any, gym_id: uuid.UUID, branch_id: uuid.UUID) -> Branch:
    branch: Branch | None = await s.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.gym_id == gym_id)
    )
    if branch is None:
        raise NotFoundError("Branch not found")
    return branch


@router.get("", response_model=list[BranchOut])
async def list_branches(
    ctx: CanRead,
    res: Res,
    status_filter: Annotated[Literal["active", "inactive"] | None, Query(alias="status")] = None,
) -> list[BranchOut]:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        q = select(Branch).where(Branch.gym_id == ctx.tenant_id)
        if status_filter:
            q = q.where(Branch.status == status_filter)
        rows = await s.scalars(q.order_by(Branch.status, Branch.name))
        return [BranchOut.of(b) for b in rows]


@router.get("/{branch_id}", response_model=BranchOut)
async def get_branch(branch_id: uuid.UUID, ctx: CanRead, res: Res) -> BranchOut:
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        return BranchOut.of(await _get(s, ctx.tenant_id, branch_id))


@router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
async def create_branch(body: BranchCreate, ctx: CanManage, res: Res) -> BranchOut:
    gym_id = ctx.tenant_id
    code = body.code.upper()
    ents = await EntitlementService(res).get(gym_id)
    async with res.db.tenant_transaction(gym_id) as s:
        await enforce_limit(s, ents, F.BRANCHES_MAX, usage_query(gym_id, F.BRANCHES_MAX))
        exists = await s.scalar(
            select(func.count()).where(Branch.gym_id == gym_id, Branch.code == code)
        )
        if exists:
            raise ConflictError("A branch with this code already exists", code="DUPLICATE")
        data = body.model_dump(exclude={"opening_hours", "code"})
        branch = Branch(gym_id=gym_id, code=code, opening_hours=_hours(body.opening_hours), **data)
        s.add(branch)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise ConflictError("A branch with this code already exists", code="DUPLICATE") from exc
        await audit.record(
            s,
            "branch.created",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="branch",
            entity_id=branch.id,
            changes={"name": branch.name, "code": code},
            ip=ctx.ip,
        )
        await s.refresh(branch)
        return BranchOut.of(branch)


@router.patch("/{branch_id}", response_model=BranchOut)
async def update_branch(
    branch_id: uuid.UUID, body: BranchUpdate, ctx: CanManage, res: Res
) -> BranchOut:
    gym_id = ctx.tenant_id
    changes = body.model_dump(exclude_unset=True)
    ents = await EntitlementService(res).get(gym_id)
    async with res.db.tenant_transaction(gym_id) as s:
        branch = await _get(s, gym_id, branch_id)
        if changes.get("status") == "active" and branch.status == "inactive":
            await enforce_limit(s, ents, F.BRANCHES_MAX, usage_query(gym_id, F.BRANCHES_MAX))
        if changes.get("status") == "inactive" and branch.status == "active":
            active = await s.scalar(
                select(func.count()).where(Branch.gym_id == gym_id, Branch.status == "active")
            )
            if (active or 0) <= 1:
                raise ConflictError(
                    "A gym needs at least one active branch", code="INVALID_STATE_TRANSITION"
                )
        for key, value in changes.items():
            if key == "opening_hours":
                branch.opening_hours = _hours(body.opening_hours)
            else:
                setattr(branch, key, value)
        await s.flush()
        await audit.record(
            s,
            "branch.updated",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="branch",
            entity_id=branch.id,
            changes={k: v for k, v in changes.items() if k != "opening_hours"},
            ip=ctx.ip,
        )
        await s.refresh(branch)
        return BranchOut.of(branch)
