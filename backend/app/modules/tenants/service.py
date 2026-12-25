"""Minimal tenant management used by auth, invitations and the seed scripts.
Phase 3 adds the platform-facing gym CRUD/onboarding API on top of this."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ValidationFailedError
from app.core.ids import new_id
from app.database.session import Database
from app.modules.staff.models import GymUserRole, Role
from app.modules.tenants.models import (
    Branch,
    Gym,
    GymStatus,
    GymUser,
    GymUserKind,
    GymUserStatus,
)
from app.security.permissions import TEMPLATES, RoleTemplate

SessionHook = Callable[[AsyncSession, Gym], Awaitable[None]]

# The system role a gym user of each kind receives by default.
DEFAULT_TEMPLATE_FOR_KIND: dict[str, RoleTemplate] = {
    GymUserKind.OWNER: RoleTemplate.OWNER,
    GymUserKind.STAFF: RoleTemplate.FRONT_DESK,
    GymUserKind.TRAINER: RoleTemplate.TRAINER,
    GymUserKind.MEMBER: RoleTemplate.MEMBER,
}


@dataclass(frozen=True, slots=True)
class Membership:
    gym_id: uuid.UUID
    gym_name: str
    gym_slug: str
    gym_status: str
    gym_user_id: uuid.UUID
    kind: str
    status: str


async def create_gym(
    db: Database,
    *,
    name: str,
    slug: str,
    timezone: str = "Asia/Kolkata",
    country: str = "IN",
    currency: str = "INR",
    legal_name: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    created_by: uuid.UUID | None = None,
    session_hook: "SessionHook | None" = None,
) -> Gym:
    """Create a gym with its system roles and a "Main" branch, in one tenant transaction bound
    to the new id. ``session_hook`` runs inside that transaction (e.g. to add an invitation)."""
    gym_id = new_id()
    async with db.tenant_transaction(gym_id) as session:
        if await session.scalar(select(Gym.id).where(Gym.slug == slug)):
            raise ValidationFailedError(
                "This web address is taken. Choose another.", field="slug", code="DUPLICATE"
            )
        gym = Gym(
            id=gym_id,
            name=name,
            slug=slug,
            timezone=timezone,
            country=country,
            currency=currency,
            legal_name=legal_name,
            contact_email=contact_email,
            contact_phone=contact_phone,
            created_by=created_by,
            status=GymStatus.ACTIVE,
        )
        session.add(gym)
        await session.flush()
        await seed_system_roles(session, gym_id)
        session.add(Branch(gym_id=gym_id, name="Main", code="MAIN"))
        await session.flush()
        if session_hook is not None:
            await session_hook(session, gym)
    return gym


async def seed_system_roles(session: AsyncSession, gym_id: uuid.UUID) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    for template, spec in TEMPLATES.items():
        role = Role(
            gym_id=gym_id,
            name=spec.name,
            description=spec.description,
            is_system=True,
            template_key=template.value,
        )
        session.add(role)
        roles[template.value] = role
    await session.flush()
    return roles


async def system_role(session: AsyncSession, gym_id: uuid.UUID, template: str) -> Role | None:
    result: Role | None = await session.scalar(
        select(Role).where(Role.gym_id == gym_id, Role.template_key == template)
    )
    return result


async def add_gym_user(
    session: AsyncSession,
    *,
    gym_id: uuid.UUID,
    user_id: uuid.UUID,
    kind: str,
    role_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> GymUser:
    """Create (or re-activate) a membership and assign its role. Tenant transaction required."""
    existing = await session.scalar(
        select(GymUser).where(GymUser.gym_id == gym_id, GymUser.user_id == user_id)
    )
    if existing and existing.status == GymUserStatus.ACTIVE:
        raise ConflictError("This person already belongs to the gym", code="DUPLICATE")
    if role_id is None:
        role = await system_role(session, gym_id, DEFAULT_TEMPLATE_FOR_KIND[kind])
        if role is None:
            raise ConflictError("The gym has no system roles; seed them first")
        role_id = role.id

    gym_user = existing or GymUser(gym_id=gym_id, user_id=user_id, created_by=created_by)
    gym_user.kind = kind
    gym_user.status = GymUserStatus.ACTIVE
    if existing is None:
        session.add(gym_user)
    await session.flush()
    session.add(GymUserRole(gym_id=gym_id, gym_user_id=gym_user.id, role_id=role_id))
    await session.flush()
    return gym_user


async def list_memberships(session: AsyncSession, user_id: uuid.UUID) -> list[Membership]:
    """All of a user's memberships across gyms. Requires a *user* transaction (self policy)."""
    rows = await session.execute(
        select(GymUser, Gym)
        .join(Gym, Gym.id == GymUser.gym_id)
        .where(GymUser.user_id == user_id)
        .order_by(Gym.name)
    )
    return [
        Membership(
            gym_id=g.id,
            gym_name=g.name,
            gym_slug=g.slug,
            gym_status=g.status,
            gym_user_id=gu.id,
            kind=gu.kind,
            status=gu.status,
        )
        for gu, g in rows.tuples().all()
    ]


async def get_gym(session: AsyncSession, gym_id: uuid.UUID) -> Gym | None:
    return await session.get(Gym, gym_id)
