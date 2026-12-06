"""Staff and custom-role administration.

Anti-escalation rules (SECURITY.md T2):
- You can only manage a person whose current access is a subset of your own (so a manager can
  never edit or disable an owner).
- You can only grant roles, or build custom roles, from permissions you hold yourself.
- The owner role is reserved for owners; owners' roles can't be changed here.
- Nobody can disable themselves, and a gym always keeps at least one active owner.
"""

import uuid
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.staff.models import GymUserRole, Role, RolePermission
from app.modules.tenants.models import Branch, GymUser, GymUserKind, GymUserStatus
from app.security.context import AuthzCache, RequestContext
from app.security.permissions import RoleTemplate, catalog, template_permissions

STAFF_KINDS = (GymUserKind.OWNER, GymUserKind.STAFF, GymUserKind.TRAINER)


async def permissions_of_roles(
    s: AsyncSession, gym_id: uuid.UUID, roles: list[Role]
) -> frozenset[str]:
    keys: set[str] = set()
    custom = []
    for role in roles:
        if role.is_system and role.template_key:
            keys |= template_permissions(role.template_key)
        else:
            custom.append(role.id)
    if custom:
        keys |= set(
            await s.scalars(
                select(RolePermission.permission_key).where(
                    RolePermission.gym_id == gym_id, RolePermission.role_id.in_(custom)
                )
            )
        )
    return frozenset(keys)


async def _roles_of(s: AsyncSession, gym_id: uuid.UUID, gym_user_id: uuid.UUID) -> list[Role]:
    return list(
        await s.scalars(
            select(Role)
            .join(
                GymUserRole, (GymUserRole.role_id == Role.id) & (GymUserRole.gym_id == Role.gym_id)
            )
            .where(GymUserRole.gym_id == gym_id, GymUserRole.gym_user_id == gym_user_id)
        )
    )


class StaffAdminService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _load_target(
        self, s: AsyncSession, ctx: RequestContext, gym_user_id: uuid.UUID
    ) -> GymUser:
        gym_id = ctx.tenant_id
        target = await s.scalar(
            select(GymUser)
            .where(
                GymUser.id == gym_user_id, GymUser.gym_id == gym_id, GymUser.kind.in_(STAFF_KINDS)
            )
            .with_for_update()
        )
        if target is None:
            raise NotFoundError("Staff member not found")
        current = await permissions_of_roles(s, gym_id, await _roles_of(s, gym_id, target.id))
        if not current <= ctx.permissions:
            raise ForbiddenError("You can't manage someone with more access than you")
        return target

    async def update(
        self,
        ctx: RequestContext,
        gym_user_id: uuid.UUID,
        *,
        role_ids: list[uuid.UUID] | None,
        branch_scope: list[uuid.UUID] | None,
        set_branch_scope: bool,
    ) -> None:
        gym_id = ctx.tenant_id
        changes: dict[str, Any] = {}
        async with self.res.db.tenant_transaction(gym_id) as s:
            target = await self._load_target(s, ctx, gym_user_id)

            if role_ids is not None:
                if target.kind == GymUserKind.OWNER:
                    raise ValidationFailedError(
                        "Owners always have the Owner role", field="role_ids"
                    )
                if not role_ids:
                    raise ValidationFailedError("Choose at least one role", field="role_ids")
                roles = list(
                    await s.scalars(
                        select(Role).where(Role.gym_id == gym_id, Role.id.in_(set(role_ids)))
                    )
                )
                if len(roles) != len(set(role_ids)):
                    raise NotFoundError("Role not found")
                for role in roles:
                    if role.template_key in (RoleTemplate.OWNER, RoleTemplate.MEMBER):
                        raise ValidationFailedError(
                            f"The {role.name} role can't be given to staff", field="role_ids"
                        )
                if not (await permissions_of_roles(s, gym_id, roles)) <= ctx.permissions:
                    raise ForbiddenError("You can't grant roles with more access than your own")
                await s.execute(
                    delete(GymUserRole).where(
                        GymUserRole.gym_id == gym_id, GymUserRole.gym_user_id == target.id
                    )
                )
                for role in roles:
                    s.add(GymUserRole(gym_id=gym_id, gym_user_id=target.id, role_id=role.id))
                changes["roles"] = sorted(r.name for r in roles)

            if set_branch_scope:
                if branch_scope is not None:
                    ids = set(branch_scope)
                    found = await s.scalar(
                        select(func.count()).where(Branch.gym_id == gym_id, Branch.id.in_(ids))
                    )
                    if not ids or found != len(ids):
                        raise ValidationFailedError(
                            "Choose branches of this gym", field="branch_scope"
                        )
                    target.branch_scope = sorted(ids)
                else:
                    target.branch_scope = None
                changes["branch_scope"] = (
                    [str(b) for b in target.branch_scope] if target.branch_scope else "all"
                )

            await s.flush()
            await audit.record(
                s,
                "staff.updated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="gym_user",
                entity_id=target.id,
                changes=changes,
                ip=ctx.ip,
            )
            user_id = target.user_id
        await AuthzCache(self.res).bump_user(user_id)

    async def set_active(
        self, ctx: RequestContext, gym_user_id: uuid.UUID, *, active: bool
    ) -> None:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            target = await self._load_target(s, ctx, gym_user_id)
            if target.id == ctx.gym_user_id:
                raise ConflictError(
                    "You can't disable your own access", code="INVALID_STATE_TRANSITION"
                )
            wanted = GymUserStatus.ACTIVE if active else GymUserStatus.DISABLED
            if target.status == wanted:
                raise ConflictError(f"Already {wanted}", code="INVALID_STATE_TRANSITION")
            if not active and target.kind == GymUserKind.OWNER:
                owners = await s.scalar(
                    select(func.count()).where(
                        GymUser.gym_id == gym_id,
                        GymUser.kind == GymUserKind.OWNER,
                        GymUser.status == GymUserStatus.ACTIVE,
                    )
                )
                if (owners or 0) <= 1:
                    raise ConflictError(
                        "A gym needs at least one active owner", code="INVALID_STATE_TRANSITION"
                    )
            target.status = wanted
            await audit.record(
                s,
                "staff.enabled" if active else "staff.disabled",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="gym_user",
                entity_id=target.id,
                ip=ctx.ip,
            )
            user_id = target.user_id
        # Cached contexts are keyed by user version: the next request reloads and is refused.
        await AuthzCache(self.res).bump_user(user_id)


class RoleAdminService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    def _validate_keys(self, ctx: RequestContext, keys: list[str]) -> list[str]:
        known = catalog()
        unique = sorted(set(keys))
        unknown = [k for k in unique if k not in known]
        if unknown:
            raise ValidationFailedError(
                f"Unknown permissions: {', '.join(unknown)}", field="permissions"
            )
        if not set(unique) <= ctx.permissions:
            raise ForbiddenError("You can only grant permissions you have yourself")
        if not unique:
            raise ValidationFailedError("Choose at least one permission", field="permissions")
        return unique

    async def _name_free(
        self, s: AsyncSession, gym_id: uuid.UUID, name: str, exclude: uuid.UUID | None
    ) -> None:
        q = select(Role.id).where(Role.gym_id == gym_id, func.lower(Role.name) == name.lower())
        if exclude:
            q = q.where(Role.id != exclude)
        if await s.scalar(q):
            raise ConflictError("A role with this name exists", code="DUPLICATE")

    async def create(
        self, ctx: RequestContext, *, name: str, description: str | None, permissions: list[str]
    ) -> uuid.UUID:
        gym_id = ctx.tenant_id
        keys = self._validate_keys(ctx, permissions)
        async with self.res.db.tenant_transaction(gym_id) as s:
            await self._name_free(s, gym_id, name, None)
            role = Role(gym_id=gym_id, name=name, description=description, is_system=False)
            s.add(role)
            await s.flush()
            for key in keys:
                s.add(RolePermission(gym_id=gym_id, role_id=role.id, permission_key=key))
            await audit.record(
                s,
                "role.created",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="role",
                entity_id=role.id,
                changes={"name": name, "permissions": keys},
                ip=ctx.ip,
            )
            return role.id

    async def _custom(self, s: AsyncSession, gym_id: uuid.UUID, role_id: uuid.UUID) -> Role:
        role = await s.scalar(
            select(Role).where(Role.id == role_id, Role.gym_id == gym_id).with_for_update()
        )
        if role is None:
            raise NotFoundError("Role not found")
        if role.is_system:
            raise ConflictError(
                "Built-in roles can't be changed. Create a custom role instead.",
                code="SYSTEM_ROLE",
            )
        return role

    async def update(
        self,
        ctx: RequestContext,
        role_id: uuid.UUID,
        *,
        name: str | None,
        description: str | None,
        set_description: bool,
        permissions: list[str] | None,
    ) -> None:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            role = await self._custom(s, gym_id, role_id)
            current = await permissions_of_roles(s, gym_id, [role])
            if not current <= ctx.permissions:
                raise ForbiddenError("You can't edit a role with more access than your own")
            changes: dict[str, Any] = {}
            if name is not None and name != role.name:
                await self._name_free(s, gym_id, name, role.id)
                role.name, changes["name"] = name, name
            if set_description:
                role.description = description
            if permissions is not None:
                keys = self._validate_keys(ctx, permissions)
                await s.execute(
                    delete(RolePermission).where(
                        RolePermission.gym_id == gym_id, RolePermission.role_id == role.id
                    )
                )
                for key in keys:
                    s.add(RolePermission(gym_id=gym_id, role_id=role.id, permission_key=key))
                changes["added"] = sorted(set(keys) - current)
                changes["removed"] = sorted(current - set(keys))
            await audit.record(
                s,
                "role.updated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="role",
                entity_id=role.id,
                changes=changes,
                ip=ctx.ip,
            )
        # Everyone holding the role must see the new permission set immediately.
        await AuthzCache(self.res).bump_gym(gym_id)

    async def delete(self, ctx: RequestContext, role_id: uuid.UUID) -> None:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            role = await self._custom(s, gym_id, role_id)
            holders = await s.scalar(
                select(func.count()).where(
                    GymUserRole.gym_id == gym_id, GymUserRole.role_id == role.id
                )
            )
            pending = await s.scalar(
                select(func.count()).where(
                    Invitation.gym_id == gym_id,
                    Invitation.role_id == role.id,
                    Invitation.status == InvitationStatus.PENDING,
                )
            )
            if holders or pending:
                raise ConflictError(
                    "Move everyone (and pending invitations) off this role before deleting it",
                    code="ROLE_IN_USE",
                )
            used_ever = await s.scalar(
                select(func.count()).where(
                    Invitation.gym_id == gym_id, Invitation.role_id == role.id
                )
            )
            if used_ever:
                raise ConflictError(
                    "This role is referenced by past invitations and is kept for the record. "
                    "Rename it or remove its permissions instead.",
                    code="ROLE_IN_USE",
                )
            await audit.record(
                s,
                "role.deleted",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="role",
                entity_id=role.id,
                changes={"name": role.name},
                ip=ctx.ip,
            )
            await s.delete(role)
        await AuthzCache(self.res).bump_gym(gym_id)
