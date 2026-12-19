"""Achievements and the Wall of Fame, member privacy settings, and staff birthday lists.

An achievement is public only when it is approved by staff, the member has consented, and the
consent hasn't been withdrawn. Withdrawing takes it off the Wall of Fame and hides its feed post.
"""

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.community.common import (
    display_name,
    member_in_gym,
    own_member,
    privacy_map,
    shows_birthday,
)
from app.modules.community.feed import add_system_post, hide_system_post
from app.modules.community.models import Achievement, MemberPrivacySettings
from app.modules.community.schemas import (
    AchievementCreate,
    MyAchievementCreate,
    PrivacyUpdate,
)
from app.modules.members.models import Member
from app.modules.tenants.models import Gym
from app.security.context import RequestContext


def is_public(a: Achievement) -> bool:
    return a.approval_status == "approved" and a.consent_at is not None and a.withdrawn_at is None


def _state(a: Achievement) -> str:
    if a.withdrawn_at is not None:
        return "withdrawn"
    if a.approval_status == "rejected":
        return "rejected"
    if a.approval_status == "pending":
        return "awaiting_approval"
    return "public" if a.consent_at is not None else "awaiting_consent"


def _out(a: Achievement, m: Member, *, staff: bool) -> dict[str, Any]:
    return {
        "id": a.id,
        "member_id": m.id,
        "member_name": m.full_name if staff else display_name(m.first_name, m.last_name),
        "title": a.title,
        "description": a.description,
        "category": a.category,
        "achieved_on": a.achieved_on,
        "submitted_by_member": a.submitted_by_member,
        "approval_status": a.approval_status,
        "review_note": a.review_note,
        "consent_at": a.consent_at,
        "withdrawn_at": a.withdrawn_at,
        "public": is_public(a),
        "state": _state(a),
        "created_at": a.created_at,
    }


class AchievementService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _sync_post(
        self, s: AsyncSession, gym_id: uuid.UUID, a: Achievement, m: Member
    ) -> None:
        if is_public(a):
            await add_system_post(
                s,
                gym_id,
                kind="achievement",
                title=f"{display_name(m.first_name, m.last_name)}: {a.title}",
                body=a.description or "Congratulations!",
                ref_type="achievement",
                ref_id=a.id,
                branch_id=None,
            )
        else:
            await hide_system_post(s, gym_id, "achievement", a.id, "No longer public")

    async def list_all(
        self, ctx: RequestContext, state: str | None, member_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = (
                select(Achievement, Member)
                .join(Member, Member.id == Achievement.member_id)
                .where(Achievement.gym_id == ctx.tenant_id, Member.deleted_at.is_(None))
                .order_by(Achievement.created_at.desc())
                .limit(300)
            )
            if member_id is not None:
                q = q.where(Achievement.member_id == member_id)
            rows = [_out(a, m, staff=True) for a, m in (await s.execute(q)).tuples().all()]
            return [r for r in rows if state is None or r["state"] == state]

    async def create(self, ctx: RequestContext, body: AchievementCreate) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await member_in_gym(s, ctx.tenant_id, body.member_id)
            await _check_date(s, ctx.tenant_id, body.achieved_on)
            a = Achievement(
                gym_id=ctx.tenant_id,
                member_id=m.id,
                title=body.title,
                description=body.description,
                category=body.category,
                achieved_on=body.achieved_on,
                submitted_by_member=False,
                approval_status="approved",
                reviewed_by=ctx.user_id,
                reviewed_at=utcnow(),
                created_by=ctx.user_id,
            )
            s.add(a)
            await s.flush()
            await s.refresh(a)
            await audit.record(
                s,
                "achievement.created",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=m.id,
                changes={"achievement_id": str(a.id)},
                ip=ctx.ip,
            )
            from app.modules.notifications.service import notify_member

            await notify_member(
                s,
                gym_id=ctx.tenant_id,
                member_id=m.id,
                type="achievement.consent_requested",
                variables={"achievement": a.title},
                data={"achievement_id": str(a.id), "href": "/m/profile"},
                dedupe_key=f"achievement:{a.id}",
            )
            return _out(a, m, staff=True)

    async def review(
        self, ctx: RequestContext, achievement_id: uuid.UUID, approve: bool, note: str | None
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            a, m = await self._get(s, ctx.tenant_id, achievement_id)
            if a.approval_status != "pending":
                raise ConflictError("This achievement has already been reviewed")
            a.approval_status = "approved" if approve else "rejected"
            a.reviewed_by, a.reviewed_at, a.review_note = ctx.user_id, utcnow(), note
            await self._sync_post(s, ctx.tenant_id, a, m)
            await audit.record(
                s,
                "achievement.approved" if approve else "achievement.rejected",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=m.id,
                changes={"achievement_id": str(a.id)},
                ip=ctx.ip,
            )
            return _out(a, m, staff=True)

    async def remove(self, ctx: RequestContext, achievement_id: uuid.UUID) -> dict[str, Any]:
        """Staff take an achievement off the wall (kept for history)."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            a, m = await self._get(s, ctx.tenant_id, achievement_id)
            a.approval_status, a.reviewed_by, a.reviewed_at = "rejected", ctx.user_id, utcnow()
            a.review_note = a.review_note or "Removed by the gym"
            await self._sync_post(s, ctx.tenant_id, a, m)
            await audit.record(
                s,
                "achievement.removed",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=m.id,
                changes={"achievement_id": str(a.id)},
                ip=ctx.ip,
            )
            return _out(a, m, staff=True)

    async def _get(
        self,
        s: AsyncSession,
        gym_id: uuid.UUID,
        achievement_id: uuid.UUID,
        member_id: uuid.UUID | None = None,
    ) -> tuple[Achievement, Member]:
        q = (
            select(Achievement, Member)
            .join(Member, Member.id == Achievement.member_id)
            .where(Achievement.gym_id == gym_id, Achievement.id == achievement_id)
            .with_for_update(of=Achievement)
        )
        if member_id is not None:
            q = q.where(Achievement.member_id == member_id)
        row = (await s.execute(q)).tuples().first()
        if row is None:
            raise NotFoundError("Achievement not found")
        return row

    # --- member ----------------------------------------------------------------------------

    async def mine(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await own_member(s, ctx)
            rows = await s.scalars(
                select(Achievement)
                .where(Achievement.gym_id == ctx.tenant_id, Achievement.member_id == m.id)
                .order_by(Achievement.achieved_on.desc())
            )
            return [_out(a, m, staff=False) for a in rows]

    async def submit(self, ctx: RequestContext, body: MyAchievementCreate) -> dict[str, Any]:
        if not body.consent:
            raise ValidationFailedError(
                "Confirm you're happy for this to be shown to other members", field="consent"
            )
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await own_member(s, ctx)
            await _check_date(s, ctx.tenant_id, body.achieved_on)
            pending = [
                a
                for a in await s.scalars(
                    select(Achievement).where(
                        Achievement.gym_id == ctx.tenant_id,
                        Achievement.member_id == m.id,
                        Achievement.approval_status == "pending",
                    )
                )
            ]
            if len(pending) >= 5:
                raise ConflictError("You have 5 achievements waiting for review already")
            a = Achievement(
                gym_id=ctx.tenant_id,
                member_id=m.id,
                title=body.title,
                description=body.description,
                category=body.category,
                achieved_on=body.achieved_on,
                submitted_by_member=True,
                approval_status="pending",
                consent_at=utcnow(),
            )
            s.add(a)
            await s.flush()
            await s.refresh(a)
            return _out(a, m, staff=False)

    async def set_consent(
        self, ctx: RequestContext, achievement_id: uuid.UUID, consent: bool
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await own_member(s, ctx)
            a, _ = await self._get(s, ctx.tenant_id, achievement_id, member_id=m.id)
            if consent:
                a.consent_at, a.withdrawn_at = utcnow(), None
            else:
                a.withdrawn_at = utcnow()
            await self._sync_post(s, ctx.tenant_id, a, m)
            await audit.record(
                s,
                "achievement.consent_given" if consent else "achievement.consent_withdrawn",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=m.id,
                changes={"achievement_id": str(a.id)},
                ip=ctx.ip,
            )
            return _out(a, m, staff=False)

    async def wall(self, ctx: RequestContext, limit: int = 60) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            rows = (
                (
                    await s.execute(
                        select(Achievement, Member)
                        .join(Member, Member.id == Achievement.member_id)
                        .where(
                            Achievement.gym_id == ctx.tenant_id,
                            Achievement.approval_status == "approved",
                            Achievement.consent_at.is_not(None),
                            Achievement.withdrawn_at.is_(None),
                            Member.deleted_at.is_(None),
                        )
                        .order_by(Achievement.achieved_on.desc(), Achievement.created_at.desc())
                        .limit(limit)
                    )
                )
                .tuples()
                .all()
            )
            return [
                {
                    "id": a.id,
                    "name": display_name(m.first_name, m.last_name),
                    "title": a.title,
                    "description": a.description,
                    "category": a.category,
                    "achieved_on": a.achieved_on,
                }
                for a, m in rows
            ]


async def _check_date(s: AsyncSession, gym_id: uuid.UUID, d: date) -> None:
    today = local_today((await s.get_one(Gym, gym_id)).timezone)
    if d > today:
        raise ValidationFailedError("The date can't be in the future", field="achieved_on")


# --- privacy & birthdays -------------------------------------------------------------------


class PrivacyService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def get(self, ctx: RequestContext) -> dict[str, bool]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await own_member(s, ctx)
            p = (await privacy_map(s, ctx.tenant_id, [m.id])).get(m.id)
            return _privacy_out(p)

    async def update(self, ctx: RequestContext, body: PrivacyUpdate) -> dict[str, bool]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            m = await own_member(s, ctx)
            p: MemberPrivacySettings | None = await s.scalar(
                select(MemberPrivacySettings)
                .where(
                    MemberPrivacySettings.gym_id == ctx.tenant_id,
                    MemberPrivacySettings.member_id == m.id,
                )
                .with_for_update()
            )
            if p is None:
                p = MemberPrivacySettings(gym_id=ctx.tenant_id, member_id=m.id)
                p.show_birthday, p.show_in_leaderboards = False, True
                s.add(p)
            for key, value in body.model_dump(exclude_none=True).items():
                setattr(p, key, value)
            await s.flush()
            await audit.record(
                s,
                "member.privacy_updated",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=m.id,
                changes=body.model_dump(exclude_none=True),
                ip=ctx.ip,
            )
            return _privacy_out(p)

    async def birthdays(self, ctx: RequestContext, days: int) -> list[dict[str, Any]]:
        """Staff list of upcoming birthdays; ``shared`` says whether the member opted in to
        the community greeting. Staff with member access already see dates of birth."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = local_today((await s.get_one(Gym, ctx.tenant_id)).timezone)
            q = select(Member).where(
                Member.gym_id == ctx.tenant_id,
                Member.deleted_at.is_(None),
                Member.date_of_birth.is_not(None),
                Member.status.in_(("active", "grace", "frozen")),
            )
            if ctx.branch_scope is not None:
                q = q.where(Member.home_branch_id.in_(ctx.branch_scope))
            out = []
            members = list(await s.scalars(q))
            privacy = await privacy_map(s, ctx.tenant_id, [m.id for m in members])
            for m in members:
                dob = m.date_of_birth
                assert dob is not None
                nxt = _next_birthday(dob, today)
                gap = (nxt - today).days
                if gap <= days:
                    out.append(
                        {
                            "member_id": m.id,
                            "member_name": m.full_name,
                            "day": dob.day,
                            "month": dob.month,
                            "in_days": gap,
                            "shared": shows_birthday(privacy.get(m.id)),
                        }
                    )
            return sorted(out, key=lambda r: (r["in_days"], r["member_name"]))


def _privacy_out(p: MemberPrivacySettings | None) -> dict[str, bool]:
    return {
        "show_birthday": False if p is None else p.show_birthday,
        "show_in_leaderboards": True if p is None else p.show_in_leaderboards,
    }


def _next_birthday(dob: date, today: date) -> date:
    for year in (today.year, today.year + 1):
        try:
            d = date(year, dob.month, dob.day)
        except ValueError:  # 29 Feb in a non-leap year → 28 Feb
            d = date(year, 2, 28)
        if d >= today:
            return d
    return today + timedelta(days=366)
