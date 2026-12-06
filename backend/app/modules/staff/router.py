import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from app.core.errors import NotFoundError
from app.core.resources import Resources, get_resources
from app.modules.staff.manage import RoleAdminService, StaffAdminService
from app.modules.staff.permissions import ROLES_MANAGE, ROLES_READ, STAFF_MANAGE, STAFF_READ
from app.modules.staff.service import RoleRow, StaffRow, StaffService
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import require_feature
from app.schemas import Page, StrictModel
from app.security.context import RequestContext, require_permission
from app.security.permissions import catalog

router = APIRouter(tags=["staff"])
Res = Annotated[Resources, Depends(get_resources)]


class RoleRef(BaseModel):
    id: uuid.UUID
    name: str


class StaffOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    kind: str
    status: str
    roles: list[RoleRef]
    last_login_at: datetime | None
    created_at: datetime
    branch_scope: list[uuid.UUID] | None

    @classmethod
    def of(cls, r: StaffRow) -> "StaffOut":
        return cls(
            id=r.gym_user_id,
            user_id=r.user_id,
            full_name=r.full_name,
            email=r.email,
            phone=r.phone,
            kind=r.kind,
            status=r.status,
            roles=[RoleRef(id=i, name=n) for i, n in r.roles],
            last_login_at=r.last_login_at,
            created_at=r.created_at,
            branch_scope=r.branch_scope,
        )


class RoleOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    is_system: bool
    template_key: str | None
    permissions: list[str]
    member_count: int

    @classmethod
    def of(cls, r: RoleRow) -> "RoleOut":
        return cls(
            id=r.id,
            name=r.name,
            description=r.description,
            is_system=r.is_system,
            template_key=r.template_key,
            permissions=r.permissions,
            member_count=r.member_count,
        )


class PermissionOut(BaseModel):
    key: str
    module: str
    description: str


@router.get("/staff", response_model=Page[StaffOut])
async def list_staff(
    ctx: Annotated[RequestContext, Depends(require_permission(STAFF_READ))],
    res: Res,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
) -> Page[StaffOut]:
    rows, total = await StaffService(res).list_staff(ctx, page=page, page_size=page_size, q=q)
    return Page(items=[StaffOut.of(r) for r in rows], page=page, page_size=page_size, total=total)


@router.get("/staff/{gym_user_id}", response_model=StaffOut)
async def get_staff(
    gym_user_id: uuid.UUID,
    ctx: Annotated[RequestContext, Depends(require_permission(STAFF_READ))],
    res: Res,
) -> StaffOut:
    return StaffOut.of(await StaffService(res).get_staff(ctx, gym_user_id))


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    ctx: Annotated[RequestContext, Depends(require_permission(ROLES_READ))], res: Res
) -> list[RoleOut]:
    return [RoleOut.of(r) for r in await StaffService(res).list_roles(ctx)]


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(
    _: Annotated[RequestContext, Depends(require_permission(ROLES_READ))],
) -> list[PermissionOut]:
    return [
        PermissionOut(key=p.key, module=p.module, description=p.description)
        for p in sorted(catalog().values(), key=lambda p: p.key)
    ]


# --- management ----------------------------------------------------------------------------

CanManageStaff = Annotated[RequestContext, Depends(require_permission(STAFF_MANAGE))]
CanManageRoles = Annotated[RequestContext, Depends(require_permission(ROLES_MANAGE))]
CustomRolesFeature = [Depends(require_feature(F.CUSTOM_ROLES))]


class StaffUpdate(StrictModel):
    role_ids: list[uuid.UUID] | None = Field(default=None, max_length=10)
    branch_scope: list[uuid.UUID] | None = Field(
        default=None, max_length=100, description="null = all branches"
    )


@router.patch("/staff/{gym_user_id}", response_model=StaffOut)
async def update_staff(
    gym_user_id: uuid.UUID, body: StaffUpdate, ctx: CanManageStaff, res: Res
) -> StaffOut:
    await StaffAdminService(res).update(
        ctx,
        gym_user_id,
        role_ids=body.role_ids,
        branch_scope=body.branch_scope,
        set_branch_scope="branch_scope" in body.model_fields_set,
    )
    return StaffOut.of(await StaffService(res).get_staff(ctx, gym_user_id))


@router.post("/staff/{gym_user_id}/disable", response_model=StaffOut)
async def disable_staff(gym_user_id: uuid.UUID, ctx: CanManageStaff, res: Res) -> StaffOut:
    await StaffAdminService(res).set_active(ctx, gym_user_id, active=False)
    return StaffOut.of(await StaffService(res).get_staff(ctx, gym_user_id))


@router.post("/staff/{gym_user_id}/enable", response_model=StaffOut)
async def enable_staff(gym_user_id: uuid.UUID, ctx: CanManageStaff, res: Res) -> StaffOut:
    await StaffAdminService(res).set_active(ctx, gym_user_id, active=True)
    return StaffOut.of(await StaffService(res).get_staff(ctx, gym_user_id))


class RoleCreate(StrictModel):
    name: str = Field(min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] = Field(max_length=200)


class RoleUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] | None = Field(default=None, max_length=200)


async def _role(res: Resources, ctx: RequestContext, role_id: uuid.UUID) -> RoleOut:
    for r in await StaffService(res).list_roles(ctx):
        if r.id == role_id:
            return RoleOut.of(r)
    raise NotFoundError("Role not found")


@router.post(
    "/roles",
    response_model=RoleOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=CustomRolesFeature,
)
async def create_role(body: RoleCreate, ctx: CanManageRoles, res: Res) -> RoleOut:
    role_id = await RoleAdminService(res).create(
        ctx, name=body.name, description=body.description, permissions=body.permissions
    )
    return await _role(res, ctx, role_id)


@router.patch("/roles/{role_id}", response_model=RoleOut, dependencies=CustomRolesFeature)
async def update_role(
    role_id: uuid.UUID, body: RoleUpdate, ctx: CanManageRoles, res: Res
) -> RoleOut:
    await RoleAdminService(res).update(
        ctx,
        role_id,
        name=body.name,
        description=body.description,
        set_description="description" in body.model_fields_set,
        permissions=body.permissions,
    )
    return await _role(res, ctx, role_id)


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(role_id: uuid.UUID, ctx: CanManageRoles, res: Res) -> None:
    """Allowed without the custom_roles feature so a downgraded gym can still clean up."""
    await RoleAdminService(res).delete(ctx, role_id)
