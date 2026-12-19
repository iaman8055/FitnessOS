"""Shared community helpers: who the viewer is, how people are named, branch visibility and
privacy settings."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, NotFoundError
from app.modules.auth.models import User
from app.modules.community.models import MemberPrivacySettings
from app.modules.members.models import Member
from app.modules.tenants.models import Branch, GymUser, GymUserKind
from app.security.context import RequestContext

ELIGIBLE = {"active", "grace"}


def display_name(first: str, last: str | None) -> str:
    """Community-facing name: first name + last initial (SECURITY.md §9)."""
    return f"{first} {last[0].upper()}." if last else first


@dataclass(slots=True)
class Viewer:
    gym_user_id: uuid.UUID
    member: Member | None
    staff: bool

    def sees_branch(self, branch_id: uuid.UUID | None, scope: tuple[uuid.UUID, ...] | None) -> bool:
        if branch_id is None:
            return True
        if self.member is not None:
            home = self.member.home_branch_id
            return home is None or home == branch_id
        return scope is None or branch_id in scope


async def viewer(s: AsyncSession, ctx: RequestContext) -> Viewer:
    if ctx.gym_user_id is None:
        raise ForbiddenError("This is for gym users")
    if ctx.kind == "member":
        return Viewer(ctx.gym_user_id, await own_member(s, ctx), staff=False)
    return Viewer(ctx.gym_user_id, None, staff=True)


async def own_member(s: AsyncSession, ctx: RequestContext) -> Member:
    member: Member | None = await s.scalar(
        select(Member).where(
            Member.gym_id == ctx.tenant_id,
            Member.gym_user_id == ctx.gym_user_id,
            Member.deleted_at.is_(None),
        )
    )
    if member is None:
        raise NotFoundError("Your member record wasn't found. Contact the gym.")
    return member


async def member_in_gym(s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID) -> Member:
    member: Member | None = await s.scalar(
        select(Member).where(
            Member.gym_id == gym_id, Member.id == member_id, Member.deleted_at.is_(None)
        )
    )
    if member is None:
        raise NotFoundError("Member not found")
    return member


async def branch_names(s: AsyncSession, gym_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(
        (await s.execute(select(Branch.id, Branch.name).where(Branch.gym_id == gym_id)))
        .tuples()
        .all()
    )


async def check_branch(s: AsyncSession, ctx: RequestContext, branch_id: uuid.UUID | None) -> None:
    if branch_id is None:
        return
    found = await s.scalar(
        select(Branch.id).where(Branch.gym_id == ctx.tenant_id, Branch.id == branch_id)
    )
    if found is None or (ctx.branch_scope is not None and branch_id not in ctx.branch_scope):
        raise NotFoundError("Branch not found")


async def authors(
    s: AsyncSession, gym_id: uuid.UUID, gym_user_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, dict[str, Any]]:
    """gym_user_id → {"name", "role"}; members are shown as first name + initial."""
    ids = {i for i in gym_user_ids if i is not None}
    if not ids:
        return {}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    rows = await s.execute(
        select(GymUser.id, GymUser.kind, User.full_name)
        .join(User, User.id == GymUser.user_id)
        .where(GymUser.gym_id == gym_id, GymUser.id.in_(ids))
    )
    members = {
        gu: display_name(f, last)
        for gu, f, last in (
            await s.execute(
                select(Member.gym_user_id, Member.first_name, Member.last_name).where(
                    Member.gym_id == gym_id, Member.gym_user_id.in_(ids)
                )
            )
        )
        .tuples()
        .all()
    }
    for gid, kind, full_name in rows.tuples().all():
        if kind == GymUserKind.MEMBER:
            out[gid] = {"name": members.get(gid, full_name.split()[0]), "role": "member"}
        elif kind == GymUserKind.TRAINER:
            out[gid] = {"name": full_name, "role": "trainer"}
        else:
            out[gid] = {"name": full_name, "role": "staff"}
    return out


GYM_AUTHOR = {"name": "Your gym", "role": "gym"}


async def privacy_map(
    s: AsyncSession, gym_id: uuid.UUID, member_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, MemberPrivacySettings]:
    ids = set(member_ids)
    if not ids:
        return {}
    return {
        p.member_id: p
        for p in await s.scalars(
            select(MemberPrivacySettings).where(
                MemberPrivacySettings.gym_id == gym_id, MemberPrivacySettings.member_id.in_(ids)
            )
        )
    }


def shows_in_leaderboards(p: MemberPrivacySettings | None) -> bool:
    return True if p is None else p.show_in_leaderboards


def shows_birthday(p: MemberPrivacySettings | None) -> bool:
    return False if p is None else p.show_birthday
