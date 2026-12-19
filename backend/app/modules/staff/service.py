"""Read side of staff & roles for Phase 2. Phase 5 adds staff management and custom roles.

Every query filters by the context gym explicitly (layer 2) on top of RLS (layer 3). IDs from
another gym simply aren't found → 404, never 403, so existence isn't leaked.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.resources import Resources
from app.modules.auth.models import User
from app.modules.staff.models import GymUserRole, Role, RolePermission
from app.modules.tenants.models import GymUser, GymUserKind
from app.security.context import RequestContext
from app.security.permissions import template_permissions

STAFF_KINDS = (GymUserKind.OWNER, GymUserKind.STAFF, GymUserKind.TRAINER)


@dataclass(frozen=True, slots=True)
class StaffRow:
    gym_user_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    kind: str
    status: str
    last_login_at: datetime | None
    created_at: datetime
    roles: list[tuple[uuid.UUID, str]]
    branch_scope: list[uuid.UUID] | None = None


@dataclass(frozen=True, slots=True)
class RoleRow:
    id: uuid.UUID
    name: str
    description: str | None
    is_system: bool
    template_key: str | None
    permissions: list[str]
    member_count: int


async def _roles_by_gym_user(
    s: AsyncSession, gym_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, str]]]:
    if not ids:
        return {}
    rows = await s.execute(
        select(GymUserRole.gym_user_id, Role.id, Role.name)
        .join(Role, (Role.id == GymUserRole.role_id) & (Role.gym_id == GymUserRole.gym_id))
        .where(GymUserRole.gym_id == gym_id, GymUserRole.gym_user_id.in_(ids))
        .order_by(Role.name)
    )
    out: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {}
    for gu_id, role_id, name in rows.tuples().all():
        out.setdefault(gu_id, []).append((role_id, name))
    return out


def _staff_query(gym_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return (
        select(GymUser, User)
        .join(User, User.id == GymUser.user_id)
        .where(GymUser.gym_id == gym_id, GymUser.kind.in_(STAFF_KINDS))
    )


class StaffService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    @staticmethod
    def _row(gu: GymUser, u: User, roles: list[tuple[uuid.UUID, str]]) -> StaffRow:
        return StaffRow(
            gym_user_id=gu.id,
            user_id=u.id,
            full_name=u.full_name,
            email=u.email,
            phone=u.phone,
            kind=gu.kind,
            status=gu.status,
            last_login_at=gu.last_login_at,
            created_at=gu.created_at,
            roles=roles,
            branch_scope=list(gu.branch_scope) if gu.branch_scope is not None else None,
        )

    async def list_staff(
        self, ctx: RequestContext, *, page: int, page_size: int, q: str | None
    ) -> tuple[list[StaffRow], int]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            query = _staff_query(gym_id)
            if q:
                like = f"%{q.lower()}%"
                query = query.where(
                    func.lower(User.full_name).like(like) | func.lower(User.email).like(like)
                )
            total = await s.scalar(select(func.count()).select_from(query.subquery()))
            rows = (
                (
                    await s.execute(
                        query.order_by(User.full_name)
                        .limit(page_size)
                        .offset((page - 1) * page_size)
                    )
                )
                .tuples()
                .all()
            )
            roles = await _roles_by_gym_user(s, gym_id, [gu.id for gu, _ in rows])
            return [self._row(gu, u, roles.get(gu.id, [])) for gu, u in rows], int(total or 0)

    async def get_staff(self, ctx: RequestContext, gym_user_id: uuid.UUID) -> StaffRow:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            row = (
                (await s.execute(_staff_query(gym_id).where(GymUser.id == gym_user_id)))
                .tuples()
                .one_or_none()
            )
            if row is None:
                raise NotFoundError("Staff member not found")
            gu, u = row
            roles = await _roles_by_gym_user(s, gym_id, [gu.id])
            return self._row(gu, u, roles.get(gu.id, []))

    async def list_roles(self, ctx: RequestContext) -> list[RoleRow]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            counts = dict(
                (
                    await s.execute(
                        select(GymUserRole.role_id, func.count())
                        .where(GymUserRole.gym_id == gym_id)
                        .group_by(GymUserRole.role_id)
                    )
                )
                .tuples()
                .all()
            )
            roles = list(
                await s.scalars(
                    select(Role)
                    .where(Role.gym_id == gym_id)
                    .order_by(Role.is_system.desc(), Role.name)
                )
            )
            custom = [r.id for r in roles if not r.is_system]
            custom_perms: dict[uuid.UUID, list[str]] = {}
            if custom:
                for role_id, key in (
                    (
                        await s.execute(
                            select(RolePermission.role_id, RolePermission.permission_key).where(
                                RolePermission.gym_id == gym_id, RolePermission.role_id.in_(custom)
                            )
                        )
                    )
                    .tuples()
                    .all()
                ):
                    custom_perms.setdefault(role_id, []).append(key)
        return [
            RoleRow(
                id=r.id,
                name=r.name,
                description=r.description,
                is_system=r.is_system,
                template_key=r.template_key,
                permissions=sorted(
                    template_permissions(r.template_key)
                    if r.is_system and r.template_key
                    else custom_perms.get(r.id, [])
                ),
                member_count=int(counts.get(r.id, 0)),
            )
            for r in roles
        ]
