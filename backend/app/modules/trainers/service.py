"""Trainers: profiles, member assignments (resource policy for the trainer workspace) and PT
sessions.

Resource policy (SECURITY.md §3.2): a caller holding only ``members.read_assigned`` /
``trainers.workspace`` sees a member only while an *active* assignment links them; anything
else is a 404, exactly like a member of another gym.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_day_bounds, local_today
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.members.models import Member, MemberNote
from app.modules.memberships.models import MemberSubscription, SubscriptionState
from app.modules.tenants.models import Branch, Gym, GymUser, GymUserKind, GymUserStatus
from app.modules.trainers.models import TrainerAssignment, TrainerProfile, TrainerSession
from app.modules.trainers.permissions import TRAINERS_MANAGE
from app.security.context import RequestContext


def active_assignment(gym_id: uuid.UUID, trainer_gu: uuid.UUID, member_col: Any = Member.id) -> Any:
    """EXISTS clause: an active assignment links ``trainer_gu`` to the member."""
    return exists(
        select(TrainerAssignment.id).where(
            TrainerAssignment.gym_id == gym_id,
            TrainerAssignment.trainer_gym_user_id == trainer_gu,
            TrainerAssignment.member_id == member_col,
            TrainerAssignment.ends_on.is_(None),
        )
    )


async def is_assigned(
    s: AsyncSession, gym_id: uuid.UUID, trainer_gu: uuid.UUID, member_id: uuid.UUID
) -> bool:
    return bool(await s.scalar(select(active_assignment(gym_id, trainer_gu, member_id))))


@dataclass(frozen=True, slots=True)
class TrainerRow:
    gym_user: GymUser
    user: User
    profile: TrainerProfile | None
    primary_clients: int
    secondary_clients: int
    sessions_next_7_days: int


@dataclass(frozen=True, slots=True)
class ClientRow:
    assignment: TrainerAssignment
    member: Member
    current: MemberSubscription | None


@dataclass(frozen=True, slots=True)
class MemberTrainerRow:
    assignment: TrainerAssignment
    trainer_name: str


@dataclass(frozen=True, slots=True)
class SessionRow:
    session: TrainerSession
    trainer_name: str
    member_name: str
    member_code: str


async def member_trainers(
    s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID
) -> list[MemberTrainerRow]:
    rows = await s.execute(
        select(TrainerAssignment, User.full_name)
        .join(
            GymUser,
            and_(GymUser.id == TrainerAssignment.trainer_gym_user_id, GymUser.gym_id == gym_id),
        )
        .join(User, User.id == GymUser.user_id)
        .where(
            TrainerAssignment.gym_id == gym_id,
            TrainerAssignment.member_id == member_id,
            TrainerAssignment.ends_on.is_(None),
        )
        .order_by(TrainerAssignment.role, TrainerAssignment.starts_on)
    )
    return [MemberTrainerRow(a, n) for a, n in rows.tuples().all()]


class TrainerService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _today(self, s: AsyncSession, gym_id: uuid.UUID) -> tuple[date, str]:
        gym = await s.get_one(Gym, gym_id)
        return local_today(gym.timezone), gym.timezone

    async def _trainer(
        self, s: AsyncSession, gym_id: uuid.UUID, gym_user_id: uuid.UUID
    ) -> tuple[GymUser, User]:
        row = (
            (
                await s.execute(
                    select(GymUser, User)
                    .join(User, User.id == GymUser.user_id)
                    .where(
                        GymUser.id == gym_user_id,
                        GymUser.gym_id == gym_id,
                        GymUser.kind == GymUserKind.TRAINER,
                    )
                )
            )
            .tuples()
            .one_or_none()
        )
        if row is None:
            raise NotFoundError("Trainer not found")
        return row

    # --- trainers ----------------------------------------------------------------------

    async def list_trainers(
        self, ctx: RequestContext, *, include_disabled: bool
    ) -> list[TrainerRow]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            now = utcnow()
            counts = (
                select(
                    TrainerAssignment.trainer_gym_user_id.label("gu"),
                    func.count().filter(TrainerAssignment.role == "primary").label("primary"),
                    func.count().filter(TrainerAssignment.role == "secondary").label("secondary"),
                )
                .where(TrainerAssignment.gym_id == gym_id, TrainerAssignment.ends_on.is_(None))
                .group_by(TrainerAssignment.trainer_gym_user_id)
                .subquery()
            )
            sessions = (
                select(TrainerSession.trainer_gym_user_id.label("gu"), func.count().label("n"))
                .where(
                    TrainerSession.gym_id == gym_id,
                    TrainerSession.status == "scheduled",
                    TrainerSession.starts_at >= now,
                    TrainerSession.starts_at < now + timedelta(days=7),
                )
                .group_by(TrainerSession.trainer_gym_user_id)
                .subquery()
            )
            q = (
                select(
                    GymUser,
                    User,
                    TrainerProfile,
                    func.coalesce(counts.c.primary, 0),
                    func.coalesce(counts.c.secondary, 0),
                    func.coalesce(sessions.c.n, 0),
                )
                .join(User, User.id == GymUser.user_id)
                .outerjoin(
                    TrainerProfile,
                    and_(TrainerProfile.gym_user_id == GymUser.id, TrainerProfile.gym_id == gym_id),
                )
                .outerjoin(counts, counts.c.gu == GymUser.id)
                .outerjoin(sessions, sessions.c.gu == GymUser.id)
                .where(GymUser.gym_id == gym_id, GymUser.kind == GymUserKind.TRAINER)
                .order_by(User.full_name)
            )
            if not include_disabled:
                q = q.where(GymUser.status == GymUserStatus.ACTIVE)
            return [TrainerRow(*r) for r in (await s.execute(q)).tuples().all()]

    async def get_trainer(
        self, ctx: RequestContext, gym_user_id: uuid.UUID
    ) -> tuple[TrainerRow, list[ClientRow]]:
        rows = [
            r
            for r in await self.list_trainers(ctx, include_disabled=True)
            if r.gym_user.id == gym_user_id
        ]
        if not rows:
            raise NotFoundError("Trainer not found")
        return rows[0], await self.clients(ctx, gym_user_id)

    async def clients(self, ctx: RequestContext, trainer_gu: uuid.UUID) -> list[ClientRow]:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            rows = list(
                (
                    await s.execute(
                        select(TrainerAssignment, Member)
                        .join(
                            Member,
                            and_(Member.id == TrainerAssignment.member_id, Member.gym_id == gym_id),
                        )
                        .where(
                            TrainerAssignment.gym_id == gym_id,
                            TrainerAssignment.trainer_gym_user_id == trainer_gu,
                            TrainerAssignment.ends_on.is_(None),
                            Member.deleted_at.is_(None),
                        )
                        .order_by(Member.first_name, Member.last_name)
                    )
                )
                .tuples()
                .all()
            )
            current = await self._current_terms(s, gym_id, [m.id for _, m in rows])
            return [ClientRow(a, m, current.get(m.id)) for a, m in rows]

    async def _current_terms(
        self, s: AsyncSession, gym_id: uuid.UUID, member_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, MemberSubscription]:
        if not member_ids:
            return {}
        from app.modules.members.service import current_term

        subs: dict[uuid.UUID, list[MemberSubscription]] = {}
        for sub in await s.scalars(
            select(MemberSubscription).where(
                MemberSubscription.gym_id == gym_id, MemberSubscription.member_id.in_(member_ids)
            )
        ):
            subs.setdefault(sub.member_id, []).append(sub)
        out = {}
        for mid, items in subs.items():
            term = current_term(items)
            if term is not None:
                out[mid] = term
        return out

    async def update_profile(
        self, ctx: RequestContext, gym_user_id: uuid.UUID, changes: dict[str, Any]
    ) -> None:
        if gym_user_id != ctx.gym_user_id and not ctx.has(TRAINERS_MANAGE):
            raise ForbiddenError("You can only edit your own trainer profile")
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            await self._trainer(s, gym_id, gym_user_id)
            if changes.get("branch_ids"):
                ids = set(changes["branch_ids"])
                found = await s.scalar(
                    select(func.count()).where(Branch.gym_id == gym_id, Branch.id.in_(ids))
                )
                if found != len(ids):
                    raise ValidationFailedError("Choose branches of this gym", field="branch_ids")
            profile = await s.scalar(
                select(TrainerProfile)
                .where(TrainerProfile.gym_id == gym_id, TrainerProfile.gym_user_id == gym_user_id)
                .with_for_update()
            )
            if profile is None:
                profile = TrainerProfile(gym_id=gym_id, gym_user_id=gym_user_id)
                s.add(profile)
            for key, value in changes.items():
                setattr(profile, key, value)
            await s.flush()
            await audit.record(
                s,
                "trainer.profile_updated",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="gym_user",
                entity_id=gym_user_id,
                changes={k: str(v) for k, v in changes.items() if k != "bio"},
                ip=ctx.ip,
            )

    # --- assignments -------------------------------------------------------------------

    async def assign(
        self, ctx: RequestContext, trainer_gu: uuid.UUID, member_id: uuid.UUID, role: str
    ) -> TrainerAssignment:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            return await self.assign_in(s, ctx, trainer_gu, member_id, role)

    async def assign_in(
        self,
        s: AsyncSession,
        ctx: RequestContext,
        trainer_gu: uuid.UUID,
        member_id: uuid.UUID,
        role: str,
    ) -> TrainerAssignment:
        gym_id = ctx.tenant_id
        today, _ = await self._today(s, gym_id)
        gu, _user = await self._trainer(s, gym_id, trainer_gu)
        if gu.status != GymUserStatus.ACTIVE:
            raise ConflictError("This trainer's access is disabled", code="TRAINER_DISABLED")
        q = select(Member).where(
            Member.id == member_id, Member.gym_id == gym_id, Member.deleted_at.is_(None)
        )
        if ctx.branch_scope is not None:
            q = q.where(
                or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope))
            )
        member = await s.scalar(q.with_for_update())
        if member is None:
            raise NotFoundError("Member not found")

        active = list(
            await s.scalars(
                select(TrainerAssignment)
                .where(
                    TrainerAssignment.gym_id == gym_id,
                    TrainerAssignment.member_id == member.id,
                    TrainerAssignment.ends_on.is_(None),
                )
                .with_for_update()
            )
        )
        same = next((a for a in active if a.trainer_gym_user_id == trainer_gu), None)
        if same is not None and same.role == role:
            raise ConflictError("This trainer is already assigned with that role", code="DUPLICATE")
        if role == "primary":
            for other in active:
                if other.role == "primary" and other is not same:
                    other.ends_on, other.end_reason = today, "Replaced as primary trainer"
        await s.flush()
        if same is not None:
            same.role = role
            assignment = same
        else:
            assignment = TrainerAssignment(
                gym_id=gym_id,
                trainer_gym_user_id=trainer_gu,
                member_id=member.id,
                role=role,
                starts_on=today,
                assigned_by=ctx.user_id,
            )
            s.add(assignment)
        await s.flush()
        await audit.record(
            s,
            "trainer.assigned",
            gym_id=gym_id,
            actor_user_id=ctx.user_id,
            entity_type="trainer_assignment",
            entity_id=assignment.id,
            changes={
                "trainer_gym_user_id": str(trainer_gu),
                "member_id": str(member.id),
                "role": role,
            },
            ip=ctx.ip,
        )
        return assignment

    async def end_assignment(
        self, ctx: RequestContext, assignment_id: uuid.UUID, reason: str | None
    ) -> TrainerAssignment:
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            today, _ = await self._today(s, gym_id)
            a = await s.scalar(
                select(TrainerAssignment)
                .where(TrainerAssignment.id == assignment_id, TrainerAssignment.gym_id == gym_id)
                .with_for_update()
            )
            if a is None:
                raise NotFoundError("Assignment not found")
            if a.ends_on is not None:
                raise ConflictError(
                    "This assignment has already ended", code="INVALID_STATE_TRANSITION"
                )
            a.ends_on, a.end_reason = today, reason
            await audit.record(
                s,
                "trainer.unassigned",
                gym_id=gym_id,
                actor_user_id=ctx.user_id,
                entity_type="trainer_assignment",
                entity_id=a.id,
                changes={"reason": reason},
                ip=ctx.ip,
            )
            return a

    # --- assigned-member access (trainer workspace) -------------------------------------

    async def assigned_member(
        self, s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID
    ) -> Member:
        member: Member | None = await s.scalar(
            select(Member).where(
                Member.id == member_id,
                Member.gym_id == ctx.tenant_id,
                Member.deleted_at.is_(None),
                active_assignment(ctx.tenant_id, ctx.gym_user_id),  # type: ignore[arg-type]
            )
        )
        if member is None:
            raise NotFoundError("Member not found")
        return member

    async def trainer_notes(
        self, s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID
    ) -> list[tuple[MemberNote, str | None]]:
        return list(
            (
                await s.execute(
                    select(MemberNote, User.full_name)
                    .outerjoin(User, User.id == MemberNote.author_id)
                    .where(
                        MemberNote.gym_id == gym_id,
                        MemberNote.member_id == member_id,
                        MemberNote.visibility == "trainer",
                        MemberNote.deleted_at.is_(None),
                    )
                    .order_by(MemberNote.created_at.desc())
                    .limit(50)
                )
            )
            .tuples()
            .all()
        )

    # --- PT sessions -------------------------------------------------------------------

    def _session_query(self, gym_id: uuid.UUID) -> Select[Any]:
        trainer_user = (
            select(User.full_name)
            .join(GymUser, GymUser.user_id == User.id)
            .where(GymUser.id == TrainerSession.trainer_gym_user_id)
            .scalar_subquery()
        )
        return (
            select(
                TrainerSession,
                trainer_user,
                Member.first_name,
                Member.last_name,
                Member.member_code,
            )
            .join(Member, and_(Member.id == TrainerSession.member_id, Member.gym_id == gym_id))
            .where(TrainerSession.gym_id == gym_id)
        )

    async def list_sessions(
        self,
        ctx: RequestContext,
        *,
        trainer_gu: uuid.UUID | None,
        member_id: uuid.UUID | None,
        start: date,
        end: date,
    ) -> list[SessionRow]:
        gym_id = ctx.tenant_id
        if not ctx.has(TRAINERS_MANAGE):
            trainer_gu = ctx.gym_user_id  # trainers only ever see their own schedule
        async with self.res.db.tenant_transaction(gym_id) as s:
            _, tz = await self._today(s, gym_id)
            lo, _ = local_day_bounds(start, tz)
            _, hi = local_day_bounds(end, tz)
            q = self._session_query(gym_id).where(
                TrainerSession.starts_at >= lo, TrainerSession.starts_at < hi
            )
            if trainer_gu:
                q = q.where(TrainerSession.trainer_gym_user_id == trainer_gu)
            if member_id:
                q = q.where(TrainerSession.member_id == member_id)
            rows = await s.execute(q.order_by(TrainerSession.starts_at))
            return [
                SessionRow(sess, tname or "", f"{fn} {ln or ''}".strip(), code)
                for sess, tname, fn, ln, code in rows.tuples().all()
            ]

    async def _check_overlap(
        self,
        s: AsyncSession,
        gym_id: uuid.UUID,
        trainer_gu: uuid.UUID,
        starts: datetime,
        ends: datetime,
        exclude: uuid.UUID | None,
    ) -> None:
        q = select(TrainerSession.id).where(
            TrainerSession.gym_id == gym_id,
            TrainerSession.trainer_gym_user_id == trainer_gu,
            TrainerSession.status == "scheduled",
            TrainerSession.starts_at < ends,
            TrainerSession.ends_at > starts,
        )
        if exclude:
            q = q.where(TrainerSession.id != exclude)
        if await s.scalar(q.limit(1)):
            raise ConflictError(
                "The trainer already has a session at that time", code="SESSION_OVERLAP"
            )

    async def create_session(
        self,
        ctx: RequestContext,
        *,
        trainer_gu: uuid.UUID | None,
        member_id: uuid.UUID,
        starts_at: datetime,
        ends_at: datetime,
        notes: str | None,
    ) -> uuid.UUID:
        gym_id = ctx.tenant_id
        manager = ctx.has(TRAINERS_MANAGE)
        trainer_gu = trainer_gu if (manager and trainer_gu) else ctx.gym_user_id
        if trainer_gu is None:
            raise ValidationFailedError("Choose a trainer", field="trainer_gym_user_id")
        if ends_at <= starts_at or ends_at - starts_at > timedelta(hours=4):
            raise ValidationFailedError(
                "Sessions last between a few minutes and 4 hours", field="ends_at"
            )
        async with self.res.db.tenant_transaction(gym_id) as s:
            gu, _ = await self._trainer(s, gym_id, trainer_gu)
            if gu.status != GymUserStatus.ACTIVE:
                raise ConflictError("This trainer's access is disabled", code="TRAINER_DISABLED")
            member = await s.scalar(
                select(Member).where(
                    Member.id == member_id, Member.gym_id == gym_id, Member.deleted_at.is_(None)
                )
            )
            if member is None or (
                not manager and not await is_assigned(s, gym_id, trainer_gu, member_id)
            ):
                raise NotFoundError("Member not found")
            await self._check_overlap(s, gym_id, trainer_gu, starts_at, ends_at, None)
            sess = TrainerSession(
                gym_id=gym_id,
                trainer_gym_user_id=trainer_gu,
                member_id=member.id,
                branch_id=member.home_branch_id,
                starts_at=starts_at,
                ends_at=ends_at,
                notes=notes,
                status="scheduled",
                created_by=ctx.user_id,
            )
            s.add(sess)
            await s.flush()
            return sess.id

    async def update_session(
        self, ctx: RequestContext, session_id: uuid.UUID, changes: dict[str, Any]
    ) -> datetime:
        """Returns the (possibly new) start time."""
        gym_id = ctx.tenant_id
        async with self.res.db.tenant_transaction(gym_id) as s:
            q = select(TrainerSession).where(
                TrainerSession.id == session_id, TrainerSession.gym_id == gym_id
            )
            if not ctx.has(TRAINERS_MANAGE):
                q = q.where(TrainerSession.trainer_gym_user_id == ctx.gym_user_id)
            sess = await s.scalar(q.with_for_update())
            if sess is None:
                raise NotFoundError("Session not found")
            starts = changes.get("starts_at", sess.starts_at)
            ends = changes.get("ends_at", sess.ends_at)
            if ends <= starts:
                raise ValidationFailedError("A session must end after it starts", field="ends_at")
            if ("starts_at" in changes or "ends_at" in changes) and changes.get(
                "status", sess.status
            ) == "scheduled":
                await self._check_overlap(
                    s, gym_id, sess.trainer_gym_user_id, starts, ends, sess.id
                )
            for key, value in changes.items():
                setattr(sess, key, value)
            return sess.starts_at

    # --- trainer dashboard -------------------------------------------------------------

    async def my_dashboard(self, ctx: RequestContext) -> dict[str, Any]:
        gym_id = ctx.tenant_id
        trainer_gu = ctx.gym_user_id
        assert trainer_gu is not None
        clients = await self.clients(ctx, trainer_gu)
        async with self.res.db.tenant_transaction(gym_id) as s:
            today, tz = await self._today(s, gym_id)
        sessions = await self.list_sessions(
            ctx, trainer_gu=trainer_gu, member_id=None, start=today, end=today + timedelta(days=6)
        )
        ending = [
            c
            for c in clients
            if c.current is not None
            and c.current.status
            in (SubscriptionState.ACTIVE, SubscriptionState.FROZEN, SubscriptionState.GRACE)
            and c.current.end_date <= today + timedelta(days=7)
        ]
        return {
            "today": today,
            "timezone": tz,
            "clients": clients,
            "primary_clients": sum(1 for c in clients if c.assignment.role == "primary"),
            "sessions": sessions,
            "ending_soon": ending,
        }
