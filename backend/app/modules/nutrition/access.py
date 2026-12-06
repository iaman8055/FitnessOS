"""Member visibility shared by the nutrition and progress endpoints (same rules as workouts:
staff by gym + branch scope; trainers only for actively assigned members; members only self)."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.members.models import Member
from app.modules.members.permissions import MEMBERS_READ
from app.modules.trainers.service import active_assignment
from app.security.context import RequestContext


async def visible_member(s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID) -> Member:
    q = select(Member).where(
        Member.id == member_id, Member.gym_id == ctx.tenant_id, Member.deleted_at.is_(None)
    )
    if not ctx.has(MEMBERS_READ):
        q = q.where(active_assignment(ctx.tenant_id, ctx.gym_user_id))  # type: ignore[arg-type]
    elif ctx.branch_scope is not None:
        q = q.where(
            or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope))
        )
    member: Member | None = await s.scalar(q)
    if member is None:
        raise NotFoundError("Member not found")
    return member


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
