"""Workouts: exercise library, versioned plans, assignments and member logging.

Versioning (ADR-008): a plan has at most one *draft* version and any number of *published*
ones. Editing always targets the draft (created from the latest published version when
needed); publishing freezes it. Assignments point at a specific version, so a member's history
always shows exactly what they were given.

Resource policy for trainers (callers without ``members.read``): member-specific plans and
assignments are visible only for members actively assigned to them (ADR-031).
"""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select, and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.ai_plans.review import approve_if_ai
from app.modules.audit import service as audit
from app.modules.members.models import Member
from app.modules.members.permissions import MEMBERS_READ
from app.modules.tenants.models import Gym
from app.modules.trainers.service import active_assignment
from app.modules.workouts.models import (
    Exercise,
    WorkoutAssignment,
    WorkoutDay,
    WorkoutDayExercise,
    WorkoutLog,
    WorkoutPlan,
    WorkoutPlanVersion,
    WorkoutSetLog,
)
from app.modules.workouts.permissions import WORKOUTS_ASSIGN_BULK
from app.modules.workouts.schemas import (
    DayExerciseOut,
    ExerciseRef,
    WorkoutDayOut,
    WorkoutPlanDocIn,
    WorkoutSetIn,
    WorkoutVersionOut,
)
from app.security.context import RequestContext


def _assigned_only(ctx: RequestContext) -> bool:
    return not ctx.has(MEMBERS_READ)


class WorkoutService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    @staticmethod
    async def _today(s: AsyncSession, gym_id: uuid.UUID) -> date:
        return local_today((await s.get_one(Gym, gym_id)).timezone)

    # --- exercises ---------------------------------------------------------------------

    @staticmethod
    def library_query(gym_id: uuid.UUID) -> Select[Any]:
        return select(Exercise).where(or_(Exercise.gym_id.is_(None), Exercise.gym_id == gym_id))

    async def list_exercises(
        self,
        ctx: RequestContext,
        *,
        q: str | None,
        category: str | None,
        muscle: str | None,
        equipment: str | None,
        source: str | None,
        include_archived: bool,
    ) -> list[Exercise]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            query = self.library_query(ctx.tenant_id)
            if q:
                query = query.where(Exercise.name.ilike(f"%{q.strip()}%"))
            if category:
                query = query.where(Exercise.category == category)
            if muscle:
                m = muscle.lower()
                query = query.where(
                    or_(Exercise.primary_muscle == m, Exercise.secondary_muscles.contains([m]))
                )
            if equipment:
                query = query.where(Exercise.equipment.contains([equipment.lower()]))
            if source == "global":
                query = query.where(Exercise.gym_id.is_(None))
            elif source == "custom":
                query = query.where(Exercise.gym_id == ctx.tenant_id)
            if not include_archived:
                query = query.where(Exercise.status == "active")
            return list(await s.scalars(query.order_by(Exercise.name).limit(500)))

    async def create_exercise(self, ctx: RequestContext, data: dict[str, Any]) -> Exercise:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            taken = await s.scalar(
                self.library_query(ctx.tenant_id)
                .with_only_columns(Exercise.id)
                .where(func.lower(Exercise.name) == data["name"].strip().lower())
            )
            if taken:
                raise ConflictError("An exercise with this name already exists", code="DUPLICATE")
            ex = Exercise(
                gym_id=ctx.tenant_id,
                status="active",
                created_by=ctx.user_id,
                **{**data, "primary_muscle": data["primary_muscle"].lower()},
            )
            s.add(ex)
            await s.flush()
            await s.refresh(ex)
            return ex

    async def update_exercise(
        self, ctx: RequestContext, exercise_id: uuid.UUID, changes: dict[str, Any]
    ) -> Exercise:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            ex = await s.scalar(
                select(Exercise)
                .where(Exercise.id == exercise_id, Exercise.gym_id == ctx.tenant_id)
                .with_for_update()
            )
            if ex is None:
                exists_global = await s.scalar(
                    select(Exercise.id).where(Exercise.id == exercise_id, Exercise.gym_id.is_(None))
                )
                if exists_global:
                    raise ForbiddenError(
                        "Library exercises can't be edited. Create a custom one instead."
                    )
                raise NotFoundError("Exercise not found")
            for key, value in changes.items():
                if value is not None:
                    setattr(ex, key, value.lower() if key == "primary_muscle" else value)
            await s.flush()
            await s.refresh(ex)
            return ex

    async def _check_exercises(
        self, s: AsyncSession, gym_id: uuid.UUID, ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, Exercise]:
        wanted = set(ids)
        if not wanted:
            return {}
        found = {
            e.id: e
            for e in await s.scalars(self.library_query(gym_id).where(Exercise.id.in_(wanted)))
        }
        missing = wanted - set(found)
        if missing:
            raise ValidationFailedError("Some exercises aren't in your library", field="days")
        return found

    # --- plan access -------------------------------------------------------------------

    def _plans(self, ctx: RequestContext) -> Select[Any]:
        q = select(WorkoutPlan).where(WorkoutPlan.gym_id == ctx.tenant_id)
        if _assigned_only(ctx):
            q = q.where(
                or_(
                    WorkoutPlan.kind == "template",
                    active_assignment(ctx.tenant_id, ctx.gym_user_id, WorkoutPlan.member_id),  # type: ignore[arg-type]
                )
            )
        return q

    async def _plan(
        self, s: AsyncSession, ctx: RequestContext, plan_id: uuid.UUID, *, lock: bool = False
    ) -> WorkoutPlan:
        q = self._plans(ctx).where(WorkoutPlan.id == plan_id)
        plan: WorkoutPlan | None = await s.scalar(q.with_for_update() if lock else q)
        if plan is None:
            raise NotFoundError("Workout plan not found")
        return plan

    async def _member_visible(
        self, s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID
    ) -> Member:
        q = select(Member).where(
            Member.id == member_id, Member.gym_id == ctx.tenant_id, Member.deleted_at.is_(None)
        )
        if _assigned_only(ctx):
            q = q.where(active_assignment(ctx.tenant_id, ctx.gym_user_id))  # type: ignore[arg-type]
        elif ctx.branch_scope is not None:
            q = q.where(
                or_(Member.home_branch_id.is_(None), Member.home_branch_id.in_(ctx.branch_scope))
            )
        member: Member | None = await s.scalar(q)
        if member is None:
            raise NotFoundError("Member not found")
        return member

    # --- documents ---------------------------------------------------------------------

    async def version_doc(self, s: AsyncSession, version: WorkoutPlanVersion) -> WorkoutVersionOut:
        days = list(
            await s.scalars(
                select(WorkoutDay)
                .where(WorkoutDay.gym_id == version.gym_id, WorkoutDay.version_id == version.id)
                .order_by(WorkoutDay.day_index)
            )
        )
        items = list(
            await s.scalars(
                select(WorkoutDayExercise)
                .where(
                    WorkoutDayExercise.gym_id == version.gym_id,
                    WorkoutDayExercise.version_id == version.id,
                )
                .order_by(WorkoutDayExercise.position)
            )
        )
        ids = {i.exercise_id for i in items} | {
            a for i in items for a in i.alternative_exercise_ids
        }
        exercises = (
            {e.id: e for e in await s.scalars(select(Exercise).where(Exercise.id.in_(ids)))}
            if ids
            else {}
        )

        def ref(eid: uuid.UUID) -> ExerciseRef:
            e = exercises.get(eid)
            return ExerciseRef(
                id=eid,
                name=e.name if e else "Unavailable exercise",
                primary_muscle=e.primary_muscle if e else "",
                equipment=list(e.equipment) if e else [],
            )

        by_day: dict[uuid.UUID, list[DayExerciseOut]] = {}
        for i in items:
            by_day.setdefault(i.day_id, []).append(
                DayExerciseOut(
                    id=i.id,
                    exercise=ref(i.exercise_id),
                    position=i.position,
                    sets=i.sets,
                    reps=i.reps,
                    load=i.load,
                    rest_sec=i.rest_sec,
                    tempo=i.tempo,
                    superset=i.superset,
                    notes=i.notes,
                    alternatives=[ref(a) for a in i.alternative_exercise_ids],
                )
            )
        return WorkoutVersionOut(
            id=version.id,
            version_no=version.version_no,
            status=version.status,
            weeks=version.weeks,
            split_name=version.split_name,
            notes=version.notes,
            change_note=version.change_note,
            published_at=version.published_at,
            days=[
                WorkoutDayOut(
                    id=d.id,
                    day_index=d.day_index,
                    title=d.title,
                    notes=d.notes,
                    est_duration_min=d.est_duration_min,
                    exercises=by_day.get(d.id, []),
                )
                for d in days
            ],
        )

    async def _write_doc(
        self, s: AsyncSession, version: WorkoutPlanVersion, doc: WorkoutPlanDocIn
    ) -> None:
        assert version.status == "draft"
        ids = [e.exercise_id for d in doc.days for e in d.exercises] + [
            a for d in doc.days for e in d.exercises for a in e.alternative_exercise_ids
        ]
        found = await self._check_exercises(s, version.gym_id, ids)
        archived = [
            found[e.exercise_id].name
            for d in doc.days
            for e in d.exercises
            if found[e.exercise_id].status != "active"
        ]
        if archived:
            raise ValidationFailedError(
                f"Archived exercises can't be added: {', '.join(sorted(set(archived)))}",
                field="days",
            )
        await s.execute(
            delete(WorkoutDay).where(
                WorkoutDay.gym_id == version.gym_id, WorkoutDay.version_id == version.id
            )
        )
        await s.flush()
        version.weeks, version.split_name, version.notes = doc.weeks, doc.split_name, doc.notes
        for di, day in enumerate(doc.days, start=1):
            d = WorkoutDay(
                gym_id=version.gym_id,
                version_id=version.id,
                day_index=di,
                title=day.title,
                notes=day.notes,
                est_duration_min=day.est_duration_min,
            )
            s.add(d)
            await s.flush()
            for pos, ex in enumerate(day.exercises, start=1):
                s.add(
                    WorkoutDayExercise(
                        gym_id=version.gym_id,
                        day_id=d.id,
                        version_id=version.id,
                        exercise_id=ex.exercise_id,
                        position=pos,
                        sets=ex.sets,
                        reps=ex.reps,
                        load=ex.load,
                        rest_sec=ex.rest_sec,
                        tempo=ex.tempo,
                        superset=ex.superset,
                        notes=ex.notes,
                        alternative_exercise_ids=[
                            a
                            for a in dict.fromkeys(ex.alternative_exercise_ids)
                            if a != ex.exercise_id
                        ],
                    )
                )
        await s.flush()

    async def _copy_version(
        self, s: AsyncSession, source: WorkoutPlanVersion, target: WorkoutPlanVersion
    ) -> None:
        target.weeks, target.split_name, target.notes = (
            source.weeks,
            source.split_name,
            source.notes,
        )
        days = list(
            await s.scalars(
                select(WorkoutDay).where(
                    WorkoutDay.gym_id == source.gym_id, WorkoutDay.version_id == source.id
                )
            )
        )
        items = list(
            await s.scalars(
                select(WorkoutDayExercise).where(
                    WorkoutDayExercise.gym_id == source.gym_id,
                    WorkoutDayExercise.version_id == source.id,
                )
            )
        )
        for d in days:
            nd = WorkoutDay(
                gym_id=target.gym_id,
                version_id=target.id,
                day_index=d.day_index,
                title=d.title,
                notes=d.notes,
                est_duration_min=d.est_duration_min,
            )
            s.add(nd)
            await s.flush()
            for i in (x for x in items if x.day_id == d.id):
                s.add(
                    WorkoutDayExercise(
                        gym_id=target.gym_id,
                        day_id=nd.id,
                        version_id=target.id,
                        exercise_id=i.exercise_id,
                        position=i.position,
                        sets=i.sets,
                        reps=i.reps,
                        load=i.load,
                        rest_sec=i.rest_sec,
                        tempo=i.tempo,
                        superset=i.superset,
                        notes=i.notes,
                        alternative_exercise_ids=list(i.alternative_exercise_ids),
                    )
                )
        await s.flush()

    async def _draft(
        self, s: AsyncSession, plan: WorkoutPlan, author: uuid.UUID, *, create: bool
    ) -> WorkoutPlanVersion | None:
        draft: WorkoutPlanVersion | None = await s.scalar(
            select(WorkoutPlanVersion)
            .where(WorkoutPlanVersion.plan_id == plan.id, WorkoutPlanVersion.status == "draft")
            .with_for_update()
        )
        if draft is not None or not create:
            return draft
        latest = await s.scalar(
            select(WorkoutPlanVersion)
            .where(WorkoutPlanVersion.plan_id == plan.id)
            .order_by(WorkoutPlanVersion.version_no.desc())
            .limit(1)
        )
        draft = WorkoutPlanVersion(
            gym_id=plan.gym_id,
            plan_id=plan.id,
            version_no=(latest.version_no + 1) if latest else 1,
            status="draft",
            author_id=author,
        )
        s.add(draft)
        await s.flush()
        if latest is not None:
            await self._copy_version(s, latest, draft)
        return draft

    # --- plans -------------------------------------------------------------------------

    async def list_plans(
        self,
        ctx: RequestContext,
        *,
        kind: str | None,
        status: str | None,
        q: str | None,
        member_id: uuid.UUID | None,
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            query = self._plans(ctx)
            if kind:
                query = query.where(WorkoutPlan.kind == kind)
            if status:
                query = query.where(WorkoutPlan.status == status)
            else:
                query = query.where(WorkoutPlan.status != "archived")
            if q:
                query = query.where(WorkoutPlan.name.ilike(f"%{q.strip()}%"))
            if member_id:
                query = query.where(WorkoutPlan.member_id == member_id)
            plans = list(await s.scalars(query.order_by(WorkoutPlan.updated_at.desc()).limit(200)))
            return await self._summaries(s, ctx.tenant_id, plans)

    async def _summaries(
        self, s: AsyncSession, gym_id: uuid.UUID, plans: list[WorkoutPlan]
    ) -> list[dict[str, Any]]:
        ids = [p.id for p in plans]
        if not ids:
            return []
        drafts = set(
            await s.scalars(
                select(WorkoutPlanVersion.plan_id).where(
                    WorkoutPlanVersion.plan_id.in_(ids), WorkoutPlanVersion.status == "draft"
                )
            )
        )
        active = dict(
            (
                await s.execute(
                    select(WorkoutAssignment.plan_id, func.count())
                    .where(
                        WorkoutAssignment.gym_id == gym_id,
                        WorkoutAssignment.plan_id.in_(ids),
                        WorkoutAssignment.ended_at.is_(None),
                    )
                    .group_by(WorkoutAssignment.plan_id)
                )
            )
            .tuples()
            .all()
        )
        version_ids = [p.current_version_id for p in plans if p.current_version_id]
        days = (
            dict(
                (
                    await s.execute(
                        select(WorkoutDay.version_id, func.count())
                        .where(WorkoutDay.gym_id == gym_id, WorkoutDay.version_id.in_(version_ids))
                        .group_by(WorkoutDay.version_id)
                    )
                )
                .tuples()
                .all()
            )
            if version_ids
            else {}
        )
        member_ids = {p.member_id for p in plans if p.member_id}
        names = (
            {
                m.id: m.full_name
                for m in await s.scalars(
                    select(Member).where(Member.gym_id == gym_id, Member.id.in_(member_ids))
                )
            }
            if member_ids
            else {}
        )
        return [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "goal": p.goal,
                "level": p.level,
                "kind": p.kind,
                "member_id": p.member_id,
                "member_name": names.get(p.member_id) if p.member_id else None,
                "status": p.status,
                "origin": p.origin,
                "current_version_id": p.current_version_id,
                "has_draft": p.id in drafts,
                "days_per_week": days.get(p.current_version_id) if p.current_version_id else None,
                "active_assignments": int(active.get(p.id, 0)),
                "updated_at": p.updated_at,
            }
            for p in plans
        ]

    async def create_plan(self, ctx: RequestContext, data: dict[str, Any]) -> uuid.UUID:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if data["kind"] == "member":
                if not data.get("member_id"):
                    raise ValidationFailedError(
                        "Choose the member this plan is for", field="member_id"
                    )
                await self._member_visible(s, ctx, data["member_id"])
            else:
                data["member_id"] = None
            plan = WorkoutPlan(
                gym_id=ctx.tenant_id,
                status="draft",
                origin="manual",
                created_by=ctx.user_id,
                **data,
            )
            s.add(plan)
            await s.flush()
            s.add(
                WorkoutPlanVersion(
                    gym_id=ctx.tenant_id,
                    plan_id=plan.id,
                    version_no=1,
                    status="draft",
                    author_id=ctx.user_id,
                )
            )
            await audit.record(
                s,
                "workout_plan.created",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="workout_plan",
                entity_id=plan.id,
                changes={"name": plan.name, "kind": plan.kind},
                ip=ctx.ip,
            )
            return plan.id

    async def detail(self, ctx: RequestContext, plan_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id)
            summary = (await self._summaries(s, ctx.tenant_id, [plan]))[0]
            versions = list(
                await s.scalars(
                    select(WorkoutPlanVersion)
                    .where(WorkoutPlanVersion.plan_id == plan.id)
                    .order_by(WorkoutPlanVersion.version_no.desc())
                )
            )
            per_version = dict(
                (
                    await s.execute(
                        select(WorkoutAssignment.version_id, func.count())
                        .where(
                            WorkoutAssignment.plan_id == plan.id,
                            WorkoutAssignment.ended_at.is_(None),
                        )
                        .group_by(WorkoutAssignment.version_id)
                    )
                )
                .tuples()
                .all()
            )
            editable = next((v for v in versions if v.status == "draft"), None) or next(
                (v for v in versions if v.id == plan.current_version_id), None
            )
            return {
                **summary,
                "versions": [
                    {
                        "id": v.id,
                        "version_no": v.version_no,
                        "status": v.status,
                        "change_note": v.change_note,
                        "published_at": v.published_at,
                        "active_assignments": int(per_version.get(v.id, 0)),
                    }
                    for v in versions
                ],
                "editable": await self.version_doc(s, editable) if editable else None,
            }

    async def version(
        self, ctx: RequestContext, plan_id: uuid.UUID, version_id: uuid.UUID
    ) -> WorkoutVersionOut:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id)
            v = await s.scalar(
                select(WorkoutPlanVersion).where(
                    WorkoutPlanVersion.id == version_id, WorkoutPlanVersion.plan_id == plan.id
                )
            )
            if v is None:
                raise NotFoundError("Version not found")
            return await self.version_doc(s, v)

    async def update_plan(
        self, ctx: RequestContext, plan_id: uuid.UUID, changes: dict[str, Any]
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id, lock=True)
            for key, value in changes.items():
                if value is not None or key == "description":
                    setattr(plan, key, value)

    async def save_draft(
        self, ctx: RequestContext, plan_id: uuid.UUID, doc: WorkoutPlanDocIn
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if plan.status == "archived":
                raise ConflictError("Unarchive the plan to edit it", code="PLAN_ARCHIVED")
            draft = await self._draft(s, plan, ctx.user_id, create=True)
            assert draft is not None
            await self._write_doc(s, draft, doc)
            plan.updated_at = utcnow()

    async def discard_draft(self, ctx: RequestContext, plan_id: uuid.UUID) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if plan.current_version_id is None:
                raise ConflictError(
                    "This plan has never been published; delete or archive it instead",
                    code="NO_PUBLISHED_VERSION",
                )
            draft = await self._draft(s, plan, ctx.user_id, create=False)
            if draft is None:
                raise NotFoundError("There is no draft")
            await s.delete(draft)

    async def publish(
        self,
        ctx: RequestContext,
        plan_id: uuid.UUID,
        change_note: str | None,
        move: bool,
        ai_reviewed: bool = False,
    ) -> int:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if plan.status == "archived":
                raise ConflictError("Unarchive the plan to publish it", code="PLAN_ARCHIVED")
            await approve_if_ai(s, ctx, plan, ai_reviewed, "workout_plan")
            draft = await self._draft(s, plan, ctx.user_id, create=False)
            if draft is None:
                raise ConflictError("Nothing to publish: there is no draft", code="NO_DRAFT")
            day_count = await s.scalar(
                select(func.count()).where(WorkoutDay.version_id == draft.id)
            )
            empty_days = await s.scalar(
                select(func.count()).where(
                    WorkoutDay.version_id == draft.id,
                    ~select(WorkoutDayExercise.id)
                    .where(WorkoutDayExercise.day_id == WorkoutDay.id)
                    .exists(),
                )
            )
            if not day_count or empty_days:
                raise ValidationFailedError(
                    "Every day needs at least one exercise before publishing", field="days"
                )
            draft.status, draft.published_at, draft.published_by = (
                "published",
                utcnow(),
                ctx.user_id,
            )
            draft.change_note = change_note
            plan.current_version_id, plan.status = draft.id, "published"
            moved = 0
            if move:
                for a in list(
                    await s.scalars(
                        select(WorkoutAssignment)
                        .where(
                            WorkoutAssignment.gym_id == ctx.tenant_id,
                            WorkoutAssignment.plan_id == plan.id,
                            WorkoutAssignment.ended_at.is_(None),
                            WorkoutAssignment.version_id != draft.id,
                        )
                        .with_for_update()
                    )
                ):
                    a.ended_at, a.ends_on, a.end_reason = (
                        utcnow(),
                        today,
                        f"Moved to version {draft.version_no}",
                    )
                    await s.flush()
                    s.add(
                        WorkoutAssignment(
                            gym_id=ctx.tenant_id,
                            plan_id=plan.id,
                            version_id=draft.id,
                            member_id=a.member_id,
                            starts_on=today,
                            assigned_by=ctx.user_id,
                        )
                    )
                    moved += 1
            await audit.record(
                s,
                "workout_plan.published",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="workout_plan",
                entity_id=plan.id,
                changes={"version": draft.version_no, "moved_assignments": moved},
                ip=ctx.ip,
            )
            return moved

    async def duplicate(
        self,
        ctx: RequestContext,
        plan_id: uuid.UUID,
        name: str,
        kind: str,
        member_id: uuid.UUID | None,
    ) -> uuid.UUID:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            src = await self._plan(s, ctx, plan_id)
            if kind == "member":
                if member_id is None:
                    raise ValidationFailedError(
                        "Choose the member this plan is for", field="member_id"
                    )
                await self._member_visible(s, ctx, member_id)
            else:
                member_id = None
            source_version = await s.scalar(
                select(WorkoutPlanVersion)
                .where(WorkoutPlanVersion.plan_id == src.id)
                .order_by(
                    (WorkoutPlanVersion.status == "draft").desc(),
                    WorkoutPlanVersion.version_no.desc(),
                )
                .limit(1)
            )
            plan = WorkoutPlan(
                gym_id=ctx.tenant_id,
                name=name,
                description=src.description,
                goal=src.goal,
                level=src.level,
                kind=kind,
                member_id=member_id,
                status="draft",
                origin=src.origin,
                created_by=ctx.user_id,
            )
            s.add(plan)
            await s.flush()
            draft = WorkoutPlanVersion(
                gym_id=ctx.tenant_id,
                plan_id=plan.id,
                version_no=1,
                status="draft",
                author_id=ctx.user_id,
            )
            s.add(draft)
            await s.flush()
            if source_version is not None:
                await self._copy_version(s, source_version, draft)
            return plan.id

    async def set_archived(self, ctx: RequestContext, plan_id: uuid.UUID, archived: bool) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if archived:
                active = await s.scalar(
                    select(func.count()).where(
                        WorkoutAssignment.plan_id == plan.id, WorkoutAssignment.ended_at.is_(None)
                    )
                )
                if active:
                    raise ConflictError(
                        f"{active} member(s) still follow this plan. "
                        "End or move their assignments first.",
                        code="PLAN_IN_USE",
                    )
                plan.status = "archived"
            else:
                plan.status = "published" if plan.current_version_id else "draft"

    # --- assignments -------------------------------------------------------------------

    async def assign(
        self,
        ctx: RequestContext,
        plan_id: uuid.UUID,
        member_ids: list[uuid.UUID],
        starts_on: date | None,
    ) -> tuple[int, int]:
        unique = list(dict.fromkeys(member_ids))
        if len(unique) > 1 and not ctx.has(WORKOUTS_ASSIGN_BULK):
            raise ForbiddenError(
                "Assigning to several members at once needs bulk-assign permission"
            )
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            plan = await self._plan(s, ctx, plan_id)
            if plan.status == "archived" or plan.current_version_id is None:
                raise ConflictError("Publish the plan before assigning it", code="NOT_PUBLISHED")
            if plan.kind == "member" and unique != [plan.member_id]:
                raise ValidationFailedError(
                    "This plan is personal to one member", field="member_ids"
                )
            for mid in unique:
                await self._member_visible(s, ctx, mid)
            replaced = 0
            for a in list(
                await s.scalars(
                    select(WorkoutAssignment)
                    .where(
                        WorkoutAssignment.gym_id == ctx.tenant_id,
                        WorkoutAssignment.member_id.in_(unique),
                        WorkoutAssignment.ended_at.is_(None),
                    )
                    .with_for_update()
                )
            ):
                a.ended_at, a.ends_on, a.end_reason = utcnow(), today, f"Replaced by {plan.name}"
                replaced += 1
            await s.flush()
            for mid in unique:
                s.add(
                    WorkoutAssignment(
                        gym_id=ctx.tenant_id,
                        plan_id=plan.id,
                        version_id=plan.current_version_id,
                        member_id=mid,
                        starts_on=starts_on or today,
                        assigned_by=ctx.user_id,
                    )
                )
            await audit.record(
                s,
                "workout_plan.assigned",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="workout_plan",
                entity_id=plan.id,
                changes={"members": len(unique), "replaced": replaced},
                ip=ctx.ip,
            )
            await _tell_members(s, ctx.tenant_id, unique, "workout.plan_assigned", plan, "/m/train")
            return len(unique), replaced

    async def assignments(
        self,
        ctx: RequestContext,
        *,
        member_id: uuid.UUID | None,
        plan_id: uuid.UUID | None,
        active_only: bool,
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            if member_id:
                await self._member_visible(s, ctx, member_id)
            q = (
                select(WorkoutAssignment, WorkoutPlan.name, WorkoutPlanVersion.version_no, Member)
                .join(
                    WorkoutPlan,
                    and_(
                        WorkoutPlan.id == WorkoutAssignment.plan_id,
                        WorkoutPlan.gym_id == ctx.tenant_id,
                    ),
                )
                .join(WorkoutPlanVersion, WorkoutPlanVersion.id == WorkoutAssignment.version_id)
                .join(
                    Member,
                    and_(Member.id == WorkoutAssignment.member_id, Member.gym_id == ctx.tenant_id),
                )
                .where(WorkoutAssignment.gym_id == ctx.tenant_id)
            )
            if member_id:
                q = q.where(WorkoutAssignment.member_id == member_id)
            if plan_id:
                q = q.where(WorkoutAssignment.plan_id == plan_id)
            if active_only:
                q = q.where(WorkoutAssignment.ended_at.is_(None))
            if _assigned_only(ctx):
                q = q.where(
                    active_assignment(
                        ctx.tenant_id,
                        ctx.gym_user_id,  # type: ignore[arg-type]
                        WorkoutAssignment.member_id,
                    )
                )
            rows = list(
                (await s.execute(q.order_by(WorkoutAssignment.created_at.desc()).limit(300)))
                .tuples()
                .all()
            )
            ids = [a.id for a, *_ in rows]
            stats: dict[uuid.UUID, tuple[int, date | None]] = {}
            if ids:
                for aid, n, last in (
                    (
                        await s.execute(
                            select(
                                WorkoutLog.assignment_id,
                                func.count().filter(
                                    WorkoutLog.performed_on >= today - timedelta(days=30)
                                ),
                                func.max(WorkoutLog.performed_on),
                            )
                            .where(
                                WorkoutLog.gym_id == ctx.tenant_id,
                                WorkoutLog.assignment_id.in_(ids),
                                WorkoutLog.status == "completed",
                            )
                            .group_by(WorkoutLog.assignment_id)
                        )
                    )
                    .tuples()
                    .all()
                ):
                    stats[aid] = (int(n), last)
            day_counts = (
                dict(
                    (
                        await s.execute(
                            select(WorkoutDay.version_id, func.count())
                            .where(WorkoutDay.version_id.in_({a.version_id for a, *_ in rows}))
                            .group_by(WorkoutDay.version_id)
                        )
                    )
                    .tuples()
                    .all()
                )
                if rows
                else {}
            )
            return [
                {
                    "id": a.id,
                    "plan_id": a.plan_id,
                    "plan_name": pname,
                    "version_id": a.version_id,
                    "version_no": vno,
                    "member_id": m.id,
                    "member_name": m.full_name,
                    "starts_on": a.starts_on,
                    "ended_at": a.ended_at,
                    "end_reason": a.end_reason,
                    "workouts_last_30_days": stats.get(a.id, (0, None))[0],
                    "last_workout_on": stats.get(a.id, (0, None))[1],
                    "days_per_week": int(day_counts.get(a.version_id, 0)),
                }
                for a, pname, vno, m in rows
            ]

    async def end_assignment(
        self, ctx: RequestContext, assignment_id: uuid.UUID, reason: str | None
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            a = await s.scalar(
                select(WorkoutAssignment)
                .where(
                    WorkoutAssignment.id == assignment_id, WorkoutAssignment.gym_id == ctx.tenant_id
                )
                .with_for_update()
            )
            if a is None:
                raise NotFoundError("Assignment not found")
            await self._member_visible(s, ctx, a.member_id)
            if a.ended_at is not None:
                raise ConflictError(
                    "This assignment has already ended", code="INVALID_STATE_TRANSITION"
                )
            a.ended_at, a.ends_on, a.end_reason = utcnow(), today, reason

    # --- member self-service -----------------------------------------------------------

    async def _my_member(self, s: AsyncSession, ctx: RequestContext) -> Member:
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

    async def _log_out(self, s: AsyncSession, log: WorkoutLog) -> dict[str, Any]:
        day = await s.get_one(WorkoutDay, log.day_id)
        sets = list(
            await s.scalars(
                select(WorkoutSetLog)
                .where(WorkoutSetLog.gym_id == log.gym_id, WorkoutSetLog.log_id == log.id)
                .order_by(WorkoutSetLog.day_exercise_id, WorkoutSetLog.set_no)
            )
        )
        return {
            "id": log.id,
            "day_id": log.day_id,
            "day_title": day.title,
            "performed_on": log.performed_on,
            "started_at": log.started_at,
            "completed_at": log.completed_at,
            "status": log.status,
            "perceived_effort": log.perceived_effort,
            "notes": log.notes,
            "sets": [
                {
                    "day_exercise_id": x.day_exercise_id,
                    "exercise_id": x.exercise_id,
                    "set_no": x.set_no,
                    "reps": x.reps,
                    "weight_kg": x.weight_kg,
                    "duration_sec": x.duration_sec,
                    "completed": x.completed,
                }
                for x in sets
            ],
        }

    async def my_workout(self, ctx: RequestContext) -> dict[str, Any] | None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            member = await self._my_member(s, ctx)
            a = await s.scalar(
                select(WorkoutAssignment).where(
                    WorkoutAssignment.gym_id == ctx.tenant_id,
                    WorkoutAssignment.member_id == member.id,
                    WorkoutAssignment.ended_at.is_(None),
                )
            )
            if a is None:
                return None
            plan = await s.get_one(WorkoutPlan, a.plan_id)
            version = await s.get_one(WorkoutPlanVersion, a.version_id)
            doc = await self.version_doc(s, version)
            logs = list(
                await s.scalars(
                    select(WorkoutLog)
                    .where(WorkoutLog.gym_id == ctx.tenant_id, WorkoutLog.assignment_id == a.id)
                    .order_by(WorkoutLog.started_at.desc())
                    .limit(100)
                )
            )
            active = next((lg for lg in logs if lg.status == "in_progress"), None)
            completed = [lg for lg in logs if lg.status == "completed"]
            last_completed: dict[str, date] = {}
            for lg in completed:
                last_completed.setdefault(str(lg.day_id), lg.performed_on)
            order = [d.id for d in doc.days]
            suggested = None
            if active:
                suggested = active.day_id
            elif order:
                if completed and completed[0].day_id in order:
                    suggested = order[(order.index(completed[0].day_id) + 1) % len(order)]
                else:
                    suggested = order[0]
            # Last performance per planned exercise (most recent completed sets).
            exercise_ids = {e.exercise.id for d in doc.days for e in d.exercises}
            last_perf: list[dict[str, Any]] = []
            if exercise_ids:
                rows = list(
                    (
                        await s.execute(
                            select(WorkoutSetLog, WorkoutLog.performed_on)
                            .join(
                                WorkoutLog,
                                and_(
                                    WorkoutLog.id == WorkoutSetLog.log_id,
                                    WorkoutLog.gym_id == ctx.tenant_id,
                                ),
                            )
                            .where(
                                WorkoutSetLog.gym_id == ctx.tenant_id,
                                WorkoutLog.member_id == member.id,
                                WorkoutLog.status == "completed",
                                WorkoutSetLog.exercise_id.in_(exercise_ids),
                            )
                            .order_by(WorkoutLog.performed_on.desc(), WorkoutSetLog.set_no)
                            .limit(600)
                        )
                    )
                    .tuples()
                    .all()
                )
                seen: dict[uuid.UUID, dict[str, Any]] = {}
                for x, performed in rows:
                    entry = seen.get(x.exercise_id)
                    if entry is None:
                        entry = seen[x.exercise_id] = {
                            "exercise_id": x.exercise_id,
                            "performed_on": performed,
                            "sets": [],
                        }
                    if entry["performed_on"] == performed:
                        entry["sets"].append(
                            {
                                "day_exercise_id": x.day_exercise_id,
                                "exercise_id": x.exercise_id,
                                "set_no": x.set_no,
                                "reps": x.reps,
                                "weight_kg": x.weight_kg,
                                "duration_sec": x.duration_sec,
                                "completed": x.completed,
                            }
                        )
                last_perf = list(seen.values())
            return {
                "assignment_id": a.id,
                "plan_name": plan.name,
                "plan_origin": plan.origin,
                "plan_description": plan.description,
                "version": doc,
                "starts_on": a.starts_on,
                "suggested_day_id": suggested,
                "active_log": await self._log_out(s, active) if active else None,
                "last_completed": last_completed,
                "last_performance": last_perf,
                "workouts_last_30_days": sum(
                    1 for lg in completed if lg.performed_on >= today - timedelta(days=30)
                ),
            }

    async def start_log(self, ctx: RequestContext, day_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            member = await self._my_member(s, ctx)
            a = await s.scalar(
                select(WorkoutAssignment)
                .where(
                    WorkoutAssignment.gym_id == ctx.tenant_id,
                    WorkoutAssignment.member_id == member.id,
                    WorkoutAssignment.ended_at.is_(None),
                )
                .with_for_update()
            )
            if a is None:
                raise NotFoundError("You don't have a workout plan yet")
            day = await s.scalar(
                select(WorkoutDay).where(
                    WorkoutDay.id == day_id, WorkoutDay.version_id == a.version_id
                )
            )
            if day is None:
                raise NotFoundError("That day isn't part of your plan")
            existing = await s.scalar(
                select(WorkoutLog).where(
                    WorkoutLog.gym_id == ctx.tenant_id,
                    WorkoutLog.assignment_id == a.id,
                    WorkoutLog.status == "in_progress",
                )
            )
            if existing is not None:
                if existing.day_id == day.id:
                    return await self._log_out(s, existing)
                existing.status = "abandoned"
            log = WorkoutLog(
                gym_id=ctx.tenant_id,
                assignment_id=a.id,
                member_id=member.id,
                day_id=day.id,
                performed_on=today,
                started_at=utcnow(),
                status="in_progress",
            )
            s.add(log)
            await s.flush()
            return await self._log_out(s, log)

    async def _my_log(self, s: AsyncSession, ctx: RequestContext, log_id: uuid.UUID) -> WorkoutLog:
        member = await self._my_member(s, ctx)
        log: WorkoutLog | None = await s.scalar(
            select(WorkoutLog)
            .where(
                WorkoutLog.id == log_id,
                WorkoutLog.gym_id == ctx.tenant_id,
                WorkoutLog.member_id == member.id,
            )
            .with_for_update()
        )
        if log is None:
            raise NotFoundError("Workout not found")
        return log

    async def log_set(
        self, ctx: RequestContext, log_id: uuid.UUID, body: WorkoutSetIn
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            log = await self._my_log(s, ctx, log_id)
            if log.status != "in_progress":
                raise ConflictError("This workout is finished", code="INVALID_STATE_TRANSITION")
            item = await s.scalar(
                select(WorkoutDayExercise).where(
                    WorkoutDayExercise.id == body.day_exercise_id,
                    WorkoutDayExercise.day_id == log.day_id,
                )
            )
            if item is None:
                raise NotFoundError("That exercise isn't part of today's workout")
            exercise_id = body.exercise_id or item.exercise_id
            if exercise_id not in {item.exercise_id, *item.alternative_exercise_ids}:
                raise ValidationFailedError(
                    "Only the planned exercise or an approved alternative can be logged",
                    field="exercise_id",
                )
            if body.set_no > item.sets + 5:
                raise ValidationFailedError("Too many sets for this exercise", field="set_no")
            row = await s.scalar(
                select(WorkoutSetLog).where(
                    WorkoutSetLog.log_id == log.id,
                    WorkoutSetLog.day_exercise_id == item.id,
                    WorkoutSetLog.set_no == body.set_no,
                )
            )
            if row is None:
                row = WorkoutSetLog(
                    gym_id=ctx.tenant_id,
                    log_id=log.id,
                    day_exercise_id=item.id,
                    set_no=body.set_no,
                    logged_at=utcnow(),
                    exercise_id=exercise_id,
                )
                s.add(row)
            row.exercise_id, row.reps, row.weight_kg = exercise_id, body.reps, body.weight_kg
            row.duration_sec, row.completed, row.logged_at = (
                body.duration_sec,
                body.completed,
                utcnow(),
            )
            await s.flush()
            return await self._log_out(s, log)

    async def delete_set(
        self, ctx: RequestContext, log_id: uuid.UUID, day_exercise_id: uuid.UUID, set_no: int
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            log = await self._my_log(s, ctx, log_id)
            if log.status != "in_progress":
                raise ConflictError("This workout is finished", code="INVALID_STATE_TRANSITION")
            await s.execute(
                delete(WorkoutSetLog).where(
                    WorkoutSetLog.log_id == log.id,
                    WorkoutSetLog.day_exercise_id == day_exercise_id,
                    WorkoutSetLog.set_no == set_no,
                )
            )
            return await self._log_out(s, log)

    async def finish_log(
        self,
        ctx: RequestContext,
        log_id: uuid.UUID,
        *,
        complete: bool,
        effort: int | None,
        notes: str | None,
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            log = await self._my_log(s, ctx, log_id)
            if log.status != "in_progress":
                raise ConflictError(
                    "This workout is already finished", code="INVALID_STATE_TRANSITION"
                )
            if complete:
                logged = await s.scalar(
                    select(func.count()).where(
                        WorkoutSetLog.log_id == log.id, WorkoutSetLog.completed.is_(True)
                    )
                )
                if not logged:
                    raise ValidationFailedError(
                        "Log at least one set before finishing", field="sets"
                    )
            log.status = "completed" if complete else "abandoned"
            log.completed_at = utcnow() if complete else None
            log.perceived_effort, log.notes = effort, notes
            return await self._log_out(s, log)

    async def my_history(self, ctx: RequestContext, limit: int) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await self._my_member(s, ctx)
            logs = list(
                await s.scalars(
                    select(WorkoutLog)
                    .where(
                        WorkoutLog.gym_id == ctx.tenant_id,
                        WorkoutLog.member_id == member.id,
                        WorkoutLog.status == "completed",
                    )
                    .order_by(WorkoutLog.performed_on.desc(), WorkoutLog.started_at.desc())
                    .limit(limit)
                )
            )
            return [await self._log_out(s, lg) for lg in logs]


async def _tell_members(
    s: AsyncSession,
    gym_id: uuid.UUID,
    member_ids: list[uuid.UUID],
    type_: str,
    plan: Any,
    href: str,
) -> None:
    """Notify each member (with an app login) of a newly assigned plan version."""
    from app.modules.notifications.service import notify_member

    for mid in member_ids:
        await notify_member(
            s,
            gym_id=gym_id,
            member_id=mid,
            type=type_,
            variables={"plan_name": plan.name},
            data={"plan_id": str(plan.id), "href": href},
            dedupe_key=f"{type_}:{plan.current_version_id}:{mid}",
        )
