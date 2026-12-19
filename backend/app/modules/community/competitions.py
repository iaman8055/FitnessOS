"""Competitions and leaderboards.

Scores are computed from source records each time, never stored: attendance days (distinct gym-
local dates with a non-voided check-in), completed workout sessions, or manual entries
(sum / best / lowest, audited and voided rather than edited). Leaderboards list only
participants who haven't opted out (``show_in_leaderboards``) and show first name + initial
and the score, nothing else (SECURITY.md §9). Opted-out members still see their own score.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.attendance.models import AttendanceRecord
from app.modules.audit import service as audit
from app.modules.community.common import (
    ELIGIBLE,
    branch_names,
    check_branch,
    display_name,
    member_in_gym,
    own_member,
    privacy_map,
    shows_in_leaderboards,
    viewer,
)
from app.modules.community.feed import add_system_post, hide_system_post
from app.modules.community.models import (
    Competition,
    CompetitionParticipant,
    CompetitionScoreEntry,
)
from app.modules.community.schemas import CompetitionCreate, CompetitionUpdate, ScoreCreate
from app.modules.members.models import Member
from app.modules.tenants.models import Gym
from app.modules.workouts.models import WorkoutLog
from app.security.context import RequestContext

METRIC_LABEL = {
    "attendance_days": "Days at the gym",
    "workout_sessions": "Workouts completed",
    "manual": "Score",
}


def _phase(c: Competition, today: date) -> str:
    if c.status in {"draft", "cancelled"}:
        return c.status
    if today < c.starts_on:
        return "upcoming"
    return "running" if today <= c.ends_on else "finished"


class CompetitionService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _get(
        self, s: AsyncSession, ctx: RequestContext, cid: uuid.UUID, *, lock: bool = False
    ) -> Competition:
        q = select(Competition).where(Competition.gym_id == ctx.tenant_id, Competition.id == cid)
        if lock:
            q = q.with_for_update()
        c: Competition | None = await s.scalar(q)
        if c is None:
            raise NotFoundError("Competition not found")
        return c

    async def _today(self, s: AsyncSession, gym_id: uuid.UUID) -> date:
        return local_today((await s.get_one(Gym, gym_id)).timezone)

    async def _out(
        self, s: AsyncSession, ctx: RequestContext, rows: list[Competition], member: Member | None
    ) -> list[dict[str, Any]]:
        ids = [c.id for c in rows]
        counts: dict[uuid.UUID, int] = {}
        joined: set[uuid.UUID] = set()
        if ids:
            counts = dict(
                (
                    await s.execute(
                        select(CompetitionParticipant.competition_id, func.count())
                        .where(
                            CompetitionParticipant.gym_id == ctx.tenant_id,
                            CompetitionParticipant.competition_id.in_(ids),
                            CompetitionParticipant.withdrawn_at.is_(None),
                        )
                        .group_by(CompetitionParticipant.competition_id)
                    )
                )
                .tuples()
                .all()
            )
            if member is not None:
                joined = set(
                    await s.scalars(
                        select(CompetitionParticipant.competition_id).where(
                            CompetitionParticipant.gym_id == ctx.tenant_id,
                            CompetitionParticipant.competition_id.in_(ids),
                            CompetitionParticipant.member_id == member.id,
                            CompetitionParticipant.withdrawn_at.is_(None),
                        )
                    )
                )
        branches = await branch_names(s, ctx.tenant_id)
        today = await self._today(s, ctx.tenant_id)
        return [
            {
                "id": c.id,
                "title": c.title,
                "description": c.description,
                "rules": c.rules,
                "metric": c.metric,
                "metric_label": METRIC_LABEL[c.metric],
                "unit": c.unit,
                "aggregation": c.aggregation,
                "branch_id": c.branch_id,
                "branch_name": branches.get(c.branch_id) if c.branch_id else None,
                "starts_on": c.starts_on,
                "ends_on": c.ends_on,
                "status": c.status,
                "phase": _phase(c, today),
                "participants": int(counts.get(c.id, 0)),
                "joined": (c.id in joined) if member is not None else None,
            }
            for c in rows
        ]

    async def list_all(self, ctx: RequestContext) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            q = select(Competition).where(Competition.gym_id == ctx.tenant_id)
            if not v.staff:
                q = q.where(Competition.status == "published")
            rows = [
                c
                for c in await s.scalars(q.order_by(Competition.starts_on.desc()).limit(200))
                if v.sees_branch(c.branch_id, ctx.branch_scope)
            ]
            return await self._out(s, ctx, rows, v.member)

    async def create(self, ctx: RequestContext, body: CompetitionCreate) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            await check_branch(s, ctx, body.branch_id)
            if body.metric != "manual" and body.aggregation != "sum":
                raise ValidationFailedError(
                    "Attendance and workout competitions count totals", field="aggregation"
                )
            c = Competition(
                gym_id=ctx.tenant_id,
                created_by=ctx.user_id,
                status="draft",
                **body.model_dump(exclude={"publish"}),
            )
            s.add(c)
            await s.flush()
            if body.publish:
                await self._publish(s, ctx, c)
            return (await self._out(s, ctx, [c], None))[0]

    async def update(
        self, ctx: RequestContext, cid: uuid.UUID, body: CompetitionUpdate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid, lock=True)
            if c.status == "cancelled":
                raise ConflictError("This competition is cancelled")
            data = body.model_dump(exclude_unset=True)
            if "branch_id" in data:
                await check_branch(s, ctx, data["branch_id"])
            today = await self._today(s, ctx.tenant_id)
            if c.status == "published" and c.starts_on <= today and "starts_on" in data:
                raise ConflictError("The start date can't change once it has started")
            for key, value in data.items():
                if value is None and key in {"title", "starts_on", "ends_on"}:
                    continue
                setattr(c, key, value)
            if c.ends_on < c.starts_on:
                raise ValidationFailedError("End must be on or after the start", field="ends_on")
            return (await self._out(s, ctx, [c], None))[0]

    async def publish(self, ctx: RequestContext, cid: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid, lock=True)
            if c.status != "draft":
                raise ConflictError("Only drafts can be published", code="NOT_DRAFT")
            await self._publish(s, ctx, c)
            return (await self._out(s, ctx, [c], None))[0]

    async def _publish(self, s: AsyncSession, ctx: RequestContext, c: Competition) -> None:
        c.status = "published"
        await add_system_post(
            s,
            ctx.tenant_id,
            kind="competition",
            title=c.title,
            body=c.description
            or f"{METRIC_LABEL[c.metric]}, {c.starts_on:%d %b} to {c.ends_on:%d %b}. "
            "Join in the app.",
            ref_type="competition",
            ref_id=c.id,
            branch_id=c.branch_id,
        )
        await audit.record(
            s,
            "competition.published",
            gym_id=ctx.tenant_id,
            actor_user_id=ctx.user_id,
            entity_type="competition",
            entity_id=c.id,
            ip=ctx.ip,
        )

    async def cancel(self, ctx: RequestContext, cid: uuid.UUID, reason: str) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid, lock=True)
            if c.status == "cancelled":
                raise ConflictError("Already cancelled")
            c.status = "cancelled"
            await hide_system_post(s, ctx.tenant_id, "competition", c.id, "Competition cancelled")
            await audit.record(
                s,
                "competition.cancelled",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="competition",
                entity_id=c.id,
                changes={"reason": reason},
                ip=ctx.ip,
            )
            return (await self._out(s, ctx, [c], None))[0]

    async def join(self, ctx: RequestContext, cid: uuid.UUID, join: bool) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            c = await self._get(s, ctx, cid)
            today = await self._today(s, ctx.tenant_id)
            home = member.home_branch_id
            if c.status != "published" or (c.branch_id and home and c.branch_id != home):
                raise NotFoundError("Competition not found")
            p: CompetitionParticipant | None = await s.scalar(
                select(CompetitionParticipant).where(
                    CompetitionParticipant.gym_id == ctx.tenant_id,
                    CompetitionParticipant.competition_id == c.id,
                    CompetitionParticipant.member_id == member.id,
                )
            )
            if join:
                if today > c.ends_on:
                    raise ConflictError("This competition has finished", code="COMPETITION_OVER")
                if member.status not in ELIGIBLE:
                    raise ConflictError(
                        "An active membership is needed to join", code="MEMBERSHIP_REQUIRED"
                    )
                if p is None:
                    s.add(
                        CompetitionParticipant(
                            gym_id=ctx.tenant_id, competition_id=c.id, member_id=member.id
                        )
                    )
                else:
                    p.withdrawn_at = None
            elif p is not None and p.withdrawn_at is None:
                p.withdrawn_at = utcnow()
            await s.flush()
            return (await self._out(s, ctx, [c], member))[0]

    # --- scoring ---------------------------------------------------------------------------

    async def _scores(
        self, s: AsyncSession, gym_id: uuid.UUID, c: Competition, member_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, float]:
        if not member_ids:
            return {}
        end = min(c.ends_on, await self._today(s, gym_id))
        if c.metric == "attendance_days":
            q = select(
                AttendanceRecord.member_id, func.count(func.distinct(AttendanceRecord.local_date))
            ).where(
                AttendanceRecord.gym_id == gym_id,
                AttendanceRecord.member_id.in_(member_ids),
                AttendanceRecord.voided_at.is_(None),
                AttendanceRecord.local_date >= c.starts_on,
                AttendanceRecord.local_date <= end,
            )
            if c.branch_id is not None:
                q = q.where(AttendanceRecord.branch_id == c.branch_id)
            found = dict((await s.execute(q.group_by(AttendanceRecord.member_id))).tuples().all())
            return {m: float(found.get(m, 0)) for m in member_ids}
        if c.metric == "workout_sessions":
            found = dict(
                (
                    await s.execute(
                        select(WorkoutLog.member_id, func.count())
                        .where(
                            WorkoutLog.gym_id == gym_id,
                            WorkoutLog.member_id.in_(member_ids),
                            WorkoutLog.status == "completed",
                            WorkoutLog.performed_on >= c.starts_on,
                            WorkoutLog.performed_on <= end,
                        )
                        .group_by(WorkoutLog.member_id)
                    )
                )
                .tuples()
                .all()
            )
            return {m: float(found.get(m, 0)) for m in member_ids}
        col = CompetitionScoreEntry.value
        agg = (
            func.max(col)
            if c.aggregation == "max"
            else func.min(col)
            if c.aggregation == "min"
            else func.sum(col)
        )
        manual: dict[uuid.UUID, Any] = dict(
            (
                await s.execute(
                    select(CompetitionScoreEntry.member_id, agg)
                    .where(
                        CompetitionScoreEntry.gym_id == gym_id,
                        CompetitionScoreEntry.competition_id == c.id,
                        CompetitionScoreEntry.member_id.in_(member_ids),
                        CompetitionScoreEntry.voided_at.is_(None),
                    )
                    .group_by(CompetitionScoreEntry.member_id)
                )
            )
            .tuples()
            .all()
        )
        return {m: float(v) for m, v in manual.items() if v is not None}  # no entry → no score

    async def _participants(
        self, s: AsyncSession, gym_id: uuid.UUID, cid: uuid.UUID, active_only: bool = True
    ) -> list[tuple[CompetitionParticipant, Member]]:
        q = (
            select(CompetitionParticipant, Member)
            .join(Member, Member.id == CompetitionParticipant.member_id)
            .where(
                CompetitionParticipant.gym_id == gym_id,
                CompetitionParticipant.competition_id == cid,
                Member.deleted_at.is_(None),
            )
        )
        if active_only:
            q = q.where(CompetitionParticipant.withdrawn_at.is_(None))
        return [tuple(r) for r in (await s.execute(q)).tuples().all()]  # type: ignore[misc]

    async def leaderboard(self, ctx: RequestContext, cid: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            v = await viewer(s, ctx)
            c = await self._get(s, ctx, cid)
            if not v.staff and c.status != "published":
                raise NotFoundError("Competition not found")
            parts = await self._participants(s, ctx.tenant_id, c.id)
            members = {m.id: m for _, m in parts}
            scores = await self._scores(s, ctx.tenant_id, c, list(members))
            privacy = await privacy_map(s, ctx.tenant_id, members)
            visible = {m for m in members if shows_in_leaderboards(privacy.get(m))}
            lower = c.metric == "manual" and c.aggregation == "min"
            ranked = sorted(
                (m for m in scores if m in visible),
                key=lambda m: (scores[m] if lower else -scores[m], members[m].first_name),
            )
            rows, rank, prev = [], 0, None
            for i, m in enumerate(ranked):
                if scores[m] != prev:
                    rank, prev = i + 1, scores[m]
                rows.append(
                    {
                        "rank": rank,
                        "name": display_name(members[m].first_name, members[m].last_name),
                        "score": scores[m],
                        "is_me": v.member is not None and v.member.id == m,
                    }
                )
            me = v.member.id if v.member is not None else None
            my_score = scores.get(me) if me in members else None
            my_rank = next((r["rank"] for r in rows if r["is_me"]), None)
            if my_rank is None and my_score is not None and me is not None:
                # Opted-out member: where they'd stand, shown only to them.
                better = sum(
                    1 for m in ranked if (scores[m] < my_score if lower else scores[m] > my_score)
                )
                my_rank = better + 1
            today = await self._today(s, ctx.tenant_id)
            return {
                "competition_id": c.id,
                "metric_label": METRIC_LABEL[c.metric],
                "unit": c.unit,
                "lower_is_better": lower,
                "rows": rows[:100],
                "hidden_participants": len(members) - len(visible),
                "my_score": my_score,
                "my_rank": my_rank,
                "my_hidden": me is not None and me in members and me not in visible,
                "as_of": min(today, c.ends_on),
                "note": (
                    "Only participants who show in leaderboards are listed, by first name and "
                    "initial. Scores update from check-ins and workouts as they're recorded."
                    if c.metric != "manual"
                    else "Only participants who show in leaderboards are listed. Scores are "
                    "entered by gym staff."
                ),
            }

    async def participants(self, ctx: RequestContext, cid: uuid.UUID) -> list[dict[str, Any]]:
        """Staff view: every participant, incl. opted-out and withdrawn (not a leaderboard)."""
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid)
            parts = await self._participants(s, ctx.tenant_id, c.id, active_only=False)
            scores = await self._scores(s, ctx.tenant_id, c, [m.id for _, m in parts])
            privacy = await privacy_map(s, ctx.tenant_id, [m.id for _, m in parts])
            return [
                {
                    "member_id": m.id,
                    "member_name": m.full_name,
                    "member_code": m.member_code,
                    "score": scores.get(m.id),
                    "in_leaderboard": shows_in_leaderboards(privacy.get(m.id)),
                    "withdrawn_at": p.withdrawn_at,
                    "joined_at": p.created_at,
                }
                for p, m in sorted(parts, key=lambda pm: pm[1].first_name)
            ]

    async def scores(self, ctx: RequestContext, cid: uuid.UUID) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid)
            rows = (
                (
                    await s.execute(
                        select(CompetitionScoreEntry, Member)
                        .join(Member, Member.id == CompetitionScoreEntry.member_id)
                        .where(
                            CompetitionScoreEntry.gym_id == ctx.tenant_id,
                            CompetitionScoreEntry.competition_id == c.id,
                        )
                        .order_by(CompetitionScoreEntry.created_at.desc())
                        .limit(500)
                    )
                )
                .tuples()
                .all()
            )
            return [_score_out(e, m) for e, m in rows]

    async def add_score(
        self, ctx: RequestContext, cid: uuid.UUID, body: ScoreCreate
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            c = await self._get(s, ctx, cid)
            if c.metric != "manual":
                raise ConflictError("Scores are calculated automatically for this competition")
            if c.status != "published":
                raise ConflictError("Publish the competition first")
            if not (c.starts_on <= body.recorded_on <= c.ends_on):
                raise ValidationFailedError(
                    "Date must be within the competition", field="recorded_on"
                )
            member = await member_in_gym(s, ctx.tenant_id, body.member_id)
            joined = await s.scalar(
                select(CompetitionParticipant.id).where(
                    CompetitionParticipant.gym_id == ctx.tenant_id,
                    CompetitionParticipant.competition_id == c.id,
                    CompetitionParticipant.member_id == member.id,
                    CompetitionParticipant.withdrawn_at.is_(None),
                )
            )
            if joined is None:
                raise ConflictError("This member hasn't joined the competition", code="NOT_JOINED")
            e = CompetitionScoreEntry(
                gym_id=ctx.tenant_id,
                competition_id=c.id,
                member_id=member.id,
                value=Decimal(str(body.value)),
                recorded_on=body.recorded_on,
                note=body.note,
                entered_by=ctx.user_id,
            )
            s.add(e)
            await s.flush()
            await s.refresh(e)
            await audit.record(
                s,
                "competition.score_entered",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="competition",
                entity_id=c.id,
                changes={"member_id": str(member.id), "value": body.value},
                ip=ctx.ip,
            )
            return _score_out(e, member)

    async def void_score(self, ctx: RequestContext, cid: uuid.UUID, entry_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            e: CompetitionScoreEntry | None = await s.scalar(
                select(CompetitionScoreEntry)
                .where(
                    CompetitionScoreEntry.gym_id == ctx.tenant_id,
                    CompetitionScoreEntry.competition_id == cid,
                    CompetitionScoreEntry.id == entry_id,
                )
                .with_for_update()
            )
            if e is None:
                raise NotFoundError("Score not found")
            if e.voided_at is not None:
                return
            e.voided_at, e.voided_by = utcnow(), ctx.user_id
            await audit.record(
                s,
                "competition.score_voided",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="competition",
                entity_id=cid,
                changes={"entry_id": str(e.id)},
                ip=ctx.ip,
            )


def _score_out(e: CompetitionScoreEntry, m: Member) -> dict[str, Any]:
    return {
        "id": e.id,
        "member_id": m.id,
        "member_name": m.full_name,
        "value": float(e.value),
        "recorded_on": e.recorded_on,
        "note": e.note,
        "created_at": e.created_at,
        "voided_at": e.voided_at,
    }
