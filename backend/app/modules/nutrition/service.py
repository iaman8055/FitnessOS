"""Foods, nutrition plans (versioned like workouts, ADR-032), assignments and the member's day.

A meal has options: option 1 is the plan, the others are trainer-approved alternatives. The
member's log records which option they ate, at what portion, or custom foods instead; the plan
itself is never modified, and every log write returns recalculated meal and day totals.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal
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
from app.modules.nutrition import calc
from app.modules.nutrition.access import own_member, visible_member
from app.modules.nutrition.models import (
    Food,
    NutritionAssignment,
    NutritionLog,
    NutritionLogItem,
    NutritionLogMeal,
    NutritionMeal,
    NutritionMealOption,
    NutritionOptionItem,
    NutritionPlan,
    NutritionPlanVersion,
    NutritionTarget,
)
from app.modules.nutrition.schemas import MealLogIn, NutritionDocIn
from app.modules.tenants.models import Gym
from app.modules.trainers.service import active_assignment
from app.modules.workouts.permissions import WORKOUTS_ASSIGN_BULK
from app.security.context import RequestContext

MACRO_KEYS = ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g")
ZERO = {k: 0.0 for k in MACRO_KEYS}


def _sum(rows: list[dict[str, float]]) -> dict[str, float]:
    return {k: round(sum(r[k] for r in rows), 1) for k in MACRO_KEYS}


def _scaled(m: dict[str, float], factor: float) -> dict[str, float]:
    return {k: round(v * factor, 1) for k, v in m.items()}


def _food_macros(food: Food, grams: Decimal) -> dict[str, float]:
    return calc.macros_for({k: float(getattr(food, k)) for k in MACRO_KEYS}, float(grams))


def _row_macros(row: Any) -> dict[str, float]:
    return {k: float(getattr(row, k)) for k in MACRO_KEYS}


class NutritionService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    @staticmethod
    async def _today(s: AsyncSession, gym_id: uuid.UUID) -> date:
        return local_today((await s.get_one(Gym, gym_id)).timezone)

    # --- foods -------------------------------------------------------------------------

    @staticmethod
    def foods_query(gym_id: uuid.UUID) -> Select[Any]:
        return select(Food).where(or_(Food.gym_id.is_(None), Food.gym_id == gym_id))

    async def list_foods(
        self,
        ctx: RequestContext,
        *,
        q: str | None,
        category: str | None,
        diet: str | None,
        source: str | None,
        include_archived: bool,
    ) -> list[Food]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            query = self.foods_query(ctx.tenant_id)
            if q:
                query = query.where(Food.name.ilike(f"%{q.strip()}%"))
            if category:
                query = query.where(Food.category == category)
            if diet:
                query = query.where(Food.diet_tags.contains([diet]))
            if source == "global":
                query = query.where(Food.gym_id.is_(None))
            elif source == "custom":
                query = query.where(Food.gym_id == ctx.tenant_id)
            if not include_archived:
                query = query.where(Food.status == "active")
            return list(await s.scalars(query.order_by(Food.name).limit(500)))

    async def save_food(
        self, ctx: RequestContext, food_id: uuid.UUID | None, data: dict[str, Any]
    ) -> Food:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if data.get("name"):
                q = (
                    self.foods_query(ctx.tenant_id)
                    .with_only_columns(Food.id)
                    .where(func.lower(Food.name) == data["name"].strip().lower())
                )
                if food_id:
                    q = q.where(Food.id != food_id)
                if await s.scalar(q):
                    raise ConflictError("A food with this name already exists", code="DUPLICATE")
            if food_id is None:
                food = Food(gym_id=ctx.tenant_id, status="active", created_by=ctx.user_id, **data)
                s.add(food)
            else:
                found: Food | None = await s.scalar(
                    select(Food)
                    .where(Food.id == food_id, Food.gym_id == ctx.tenant_id)
                    .with_for_update()
                )
                if found is None:
                    raise ForbiddenError(
                        "Library foods can't be edited. Add a custom food instead."
                    )
                food = found
                for k, v in data.items():
                    if v is not None:
                        setattr(food, k, v)
            await s.flush()
            await s.refresh(food)
            return food

    # --- plan access & documents -------------------------------------------------------

    def _plans(self, ctx: RequestContext) -> Select[Any]:
        q = select(NutritionPlan).where(NutritionPlan.gym_id == ctx.tenant_id)
        if not ctx.has(MEMBERS_READ):
            q = q.where(
                or_(
                    NutritionPlan.kind == "template",
                    active_assignment(ctx.tenant_id, ctx.gym_user_id, NutritionPlan.member_id),  # type: ignore[arg-type]
                )
            )
        return q

    async def _plan(
        self, s: AsyncSession, ctx: RequestContext, plan_id: uuid.UUID, *, lock: bool = False
    ) -> NutritionPlan:
        q = self._plans(ctx).where(NutritionPlan.id == plan_id)
        plan: NutritionPlan | None = await s.scalar(q.with_for_update() if lock else q)
        if plan is None:
            raise NotFoundError("Nutrition plan not found")
        return plan

    async def version_doc(self, s: AsyncSession, v: NutritionPlanVersion) -> dict[str, Any]:
        meals = list(
            await s.scalars(
                select(NutritionMeal)
                .where(NutritionMeal.version_id == v.id)
                .order_by(NutritionMeal.position)
            )
        )
        options = list(
            await s.scalars(
                select(NutritionMealOption)
                .where(NutritionMealOption.version_id == v.id)
                .order_by(NutritionMealOption.position)
            )
        )
        items = list(
            await s.scalars(
                select(NutritionOptionItem)
                .where(NutritionOptionItem.version_id == v.id)
                .order_by(NutritionOptionItem.position)
            )
        )
        by_option: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for i in items:
            by_option.setdefault(i.option_id, []).append(
                {
                    "food_id": i.food_id,
                    "food_name": i.food_name,
                    "grams": i.grams,
                    "macros": _row_macros(i),
                }
            )
        by_meal: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for o in options:
            its = by_option.get(o.id, [])
            by_meal.setdefault(o.meal_id, []).append(
                {
                    "id": o.id,
                    "position": o.position,
                    "label": o.label,
                    "items": its,
                    "macros": _sum([x["macros"] for x in its]),
                }
            )
        meal_docs: list[dict[str, Any]] = [
            {
                "id": m.id,
                "position": m.position,
                "name": m.name,
                "time_of_day": m.time_of_day,
                "notes": m.notes,
                "options": by_meal.get(m.id, []),
            }
            for m in meals
        ]
        return {
            "id": v.id,
            "version_no": v.version_no,
            "status": v.status,
            "kcal_target": v.kcal_target,
            "protein_target_g": v.protein_target_g,
            "notes": v.notes,
            "change_note": v.change_note,
            "published_at": v.published_at,
            "meals": meal_docs,
            "day_macros": _sum([m["options"][0]["macros"] for m in meal_docs if m["options"]]),
        }

    async def _write_doc(
        self, s: AsyncSession, v: NutritionPlanVersion, doc: NutritionDocIn
    ) -> None:
        ids = {i.food_id for m in doc.meals for o in m.options for i in o.items}
        foods = (
            {f.id: f for f in await s.scalars(self.foods_query(v.gym_id).where(Food.id.in_(ids)))}
            if ids
            else {}
        )
        if set(foods) != ids:
            raise ValidationFailedError("Some foods aren't in your food database", field="meals")
        inactive = sorted({f.name for f in foods.values() if f.status != "active"})
        if inactive:
            raise ValidationFailedError(
                f"Archived foods can't be added: {', '.join(inactive)}", field="meals"
            )
        await s.execute(delete(NutritionMeal).where(NutritionMeal.version_id == v.id))
        await s.flush()
        v.kcal_target, v.protein_target_g, v.notes = (
            doc.kcal_target,
            doc.protein_target_g,
            doc.notes,
        )
        for mi, meal in enumerate(doc.meals, start=1):
            m = NutritionMeal(
                gym_id=v.gym_id,
                version_id=v.id,
                position=mi,
                name=meal.name,
                time_of_day=meal.time_of_day,
                notes=meal.notes,
            )
            s.add(m)
            await s.flush()
            for oi, opt in enumerate(meal.options, start=1):
                o = NutritionMealOption(
                    gym_id=v.gym_id, meal_id=m.id, version_id=v.id, position=oi, label=opt.label
                )
                s.add(o)
                await s.flush()
                for ii, item in enumerate(opt.items, start=1):
                    food = foods[item.food_id]
                    s.add(
                        NutritionOptionItem(
                            gym_id=v.gym_id,
                            option_id=o.id,
                            version_id=v.id,
                            position=ii,
                            food_id=food.id,
                            food_name=food.name,
                            grams=item.grams,
                            **_food_macros(food, item.grams),
                        )
                    )
        await s.flush()

    async def _copy(
        self, s: AsyncSession, src: NutritionPlanVersion, dst: NutritionPlanVersion
    ) -> None:
        dst.kcal_target, dst.protein_target_g, dst.notes = (
            src.kcal_target,
            src.protein_target_g,
            src.notes,
        )
        meals = list(
            await s.scalars(select(NutritionMeal).where(NutritionMeal.version_id == src.id))
        )
        options = list(
            await s.scalars(
                select(NutritionMealOption).where(NutritionMealOption.version_id == src.id)
            )
        )
        items = list(
            await s.scalars(
                select(NutritionOptionItem).where(NutritionOptionItem.version_id == src.id)
            )
        )
        for m in meals:
            nm = NutritionMeal(
                gym_id=dst.gym_id,
                version_id=dst.id,
                position=m.position,
                name=m.name,
                time_of_day=m.time_of_day,
                notes=m.notes,
            )
            s.add(nm)
            await s.flush()
            for o in (x for x in options if x.meal_id == m.id):
                no = NutritionMealOption(
                    gym_id=dst.gym_id,
                    meal_id=nm.id,
                    version_id=dst.id,
                    position=o.position,
                    label=o.label,
                )
                s.add(no)
                await s.flush()
                for i in (x for x in items if x.option_id == o.id):
                    s.add(
                        NutritionOptionItem(
                            gym_id=dst.gym_id,
                            option_id=no.id,
                            version_id=dst.id,
                            position=i.position,
                            food_id=i.food_id,
                            food_name=i.food_name,
                            grams=i.grams,
                            **{k: getattr(i, k) for k in MACRO_KEYS},
                        )
                    )
        await s.flush()

    async def _draft(
        self, s: AsyncSession, plan: NutritionPlan, author: uuid.UUID, *, create: bool
    ) -> NutritionPlanVersion | None:
        draft: NutritionPlanVersion | None = await s.scalar(
            select(NutritionPlanVersion)
            .where(NutritionPlanVersion.plan_id == plan.id, NutritionPlanVersion.status == "draft")
            .with_for_update()
        )
        if draft is not None or not create:
            return draft
        latest = await s.scalar(
            select(NutritionPlanVersion)
            .where(NutritionPlanVersion.plan_id == plan.id)
            .order_by(NutritionPlanVersion.version_no.desc())
            .limit(1)
        )
        draft = NutritionPlanVersion(
            gym_id=plan.gym_id,
            plan_id=plan.id,
            version_no=(latest.version_no + 1) if latest else 1,
            status="draft",
            author_id=author,
        )
        s.add(draft)
        await s.flush()
        if latest is not None:
            await self._copy(s, latest, draft)
        return draft

    # --- plans -------------------------------------------------------------------------

    async def _summaries(
        self, s: AsyncSession, gym_id: uuid.UUID, plans: list[NutritionPlan]
    ) -> list[dict[str, Any]]:
        ids = [p.id for p in plans]
        if not ids:
            return []
        drafts = set(
            await s.scalars(
                select(NutritionPlanVersion.plan_id).where(
                    NutritionPlanVersion.plan_id.in_(ids), NutritionPlanVersion.status == "draft"
                )
            )
        )
        active = dict(
            (
                await s.execute(
                    select(NutritionAssignment.plan_id, func.count())
                    .where(
                        NutritionAssignment.gym_id == gym_id,
                        NutritionAssignment.plan_id.in_(ids),
                        NutritionAssignment.ended_at.is_(None),
                    )
                    .group_by(NutritionAssignment.plan_id)
                )
            )
            .tuples()
            .all()
        )
        mids = {p.member_id for p in plans if p.member_id}
        names = (
            {
                m.id: m.full_name
                for m in await s.scalars(
                    select(Member).where(Member.gym_id == gym_id, Member.id.in_(mids))
                )
            }
            if mids
            else {}
        )
        return [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "diet": p.diet,
                "kind": p.kind,
                "member_id": p.member_id,
                "member_name": names.get(p.member_id) if p.member_id else None,
                "status": p.status,
                "origin": p.origin,
                "current_version_id": p.current_version_id,
                "has_draft": p.id in drafts,
                "active_assignments": int(active.get(p.id, 0)),
                "updated_at": p.updated_at,
            }
            for p in plans
        ]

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
                query = query.where(NutritionPlan.kind == kind)
            query = (
                query.where(NutritionPlan.status == status)
                if status
                else query.where(NutritionPlan.status != "archived")
            )
            if q:
                query = query.where(NutritionPlan.name.ilike(f"%{q.strip()}%"))
            if member_id:
                query = query.where(NutritionPlan.member_id == member_id)
            plans = list(
                await s.scalars(query.order_by(NutritionPlan.updated_at.desc()).limit(200))
            )
            return await self._summaries(s, ctx.tenant_id, plans)

    async def create_plan(self, ctx: RequestContext, data: dict[str, Any]) -> uuid.UUID:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if data["kind"] == "member":
                if not data.get("member_id"):
                    raise ValidationFailedError(
                        "Choose the member this plan is for", field="member_id"
                    )
                await visible_member(s, ctx, data["member_id"])
            else:
                data["member_id"] = None
            plan = NutritionPlan(
                gym_id=ctx.tenant_id,
                status="draft",
                origin="manual",
                created_by=ctx.user_id,
                **data,
            )
            s.add(plan)
            await s.flush()
            s.add(
                NutritionPlanVersion(
                    gym_id=ctx.tenant_id,
                    plan_id=plan.id,
                    version_no=1,
                    status="draft",
                    author_id=ctx.user_id,
                )
            )
            return plan.id

    async def detail(self, ctx: RequestContext, plan_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id)
            summary = (await self._summaries(s, ctx.tenant_id, [plan]))[0]
            versions = list(
                await s.scalars(
                    select(NutritionPlanVersion)
                    .where(NutritionPlanVersion.plan_id == plan.id)
                    .order_by(NutritionPlanVersion.version_no.desc())
                )
            )
            per_version = dict(
                (
                    await s.execute(
                        select(NutritionAssignment.version_id, func.count())
                        .where(
                            NutritionAssignment.plan_id == plan.id,
                            NutritionAssignment.ended_at.is_(None),
                        )
                        .group_by(NutritionAssignment.version_id)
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
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id)
            v = await s.scalar(
                select(NutritionPlanVersion).where(
                    NutritionPlanVersion.id == version_id, NutritionPlanVersion.plan_id == plan.id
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
            for k, v in changes.items():
                if v is not None or k in ("description", "diet"):
                    setattr(plan, k, v)

    async def save_draft(
        self, ctx: RequestContext, plan_id: uuid.UUID, doc: NutritionDocIn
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
                    "This plan has never been published; archive it instead",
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
        note: str | None,
        move: bool,
        ai_reviewed: bool = False,
    ) -> int:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if plan.status == "archived":
                raise ConflictError("Unarchive the plan to publish it", code="PLAN_ARCHIVED")
            await approve_if_ai(s, ctx, plan, ai_reviewed, "nutrition_plan")
            draft = await self._draft(s, plan, ctx.user_id, create=False)
            if draft is None:
                raise ConflictError("Nothing to publish: there is no draft", code="NO_DRAFT")
            meals = await s.scalar(select(func.count()).where(NutritionMeal.version_id == draft.id))
            if not meals:
                raise ValidationFailedError(
                    "Add at least one meal before publishing", field="meals"
                )
            draft.status, draft.published_at, draft.published_by, draft.change_note = (
                "published",
                utcnow(),
                ctx.user_id,
                note,
            )
            plan.current_version_id, plan.status = draft.id, "published"
            moved = 0
            if move:
                for a in list(
                    await s.scalars(
                        select(NutritionAssignment)
                        .where(
                            NutritionAssignment.plan_id == plan.id,
                            NutritionAssignment.ended_at.is_(None),
                            NutritionAssignment.version_id != draft.id,
                        )
                        .with_for_update()
                    )
                ):
                    a.ended_at, a.end_reason = utcnow(), f"Moved to version {draft.version_no}"
                    await s.flush()
                    s.add(
                        NutritionAssignment(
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
                "nutrition_plan.published",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="nutrition_plan",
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
                await visible_member(s, ctx, member_id)
            else:
                member_id = None
            source = await s.scalar(
                select(NutritionPlanVersion)
                .where(NutritionPlanVersion.plan_id == src.id)
                .order_by(
                    (NutritionPlanVersion.status == "draft").desc(),
                    NutritionPlanVersion.version_no.desc(),
                )
                .limit(1)
            )
            plan = NutritionPlan(
                gym_id=ctx.tenant_id,
                name=name,
                description=src.description,
                diet=src.diet,
                kind=kind,
                member_id=member_id,
                status="draft",
                origin=src.origin,
                created_by=ctx.user_id,
            )
            s.add(plan)
            await s.flush()
            draft = NutritionPlanVersion(
                gym_id=ctx.tenant_id,
                plan_id=plan.id,
                version_no=1,
                status="draft",
                author_id=ctx.user_id,
            )
            s.add(draft)
            await s.flush()
            if source is not None:
                await self._copy(s, source, draft)
            return plan.id

    async def set_archived(self, ctx: RequestContext, plan_id: uuid.UUID, archived: bool) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            plan = await self._plan(s, ctx, plan_id, lock=True)
            if archived:
                active = await s.scalar(
                    select(func.count()).where(
                        NutritionAssignment.plan_id == plan.id,
                        NutritionAssignment.ended_at.is_(None),
                    )
                )
                if active:
                    raise ConflictError(
                        f"{active} member(s) still follow this plan. End their assignments first.",
                        code="PLAN_IN_USE",
                    )
                plan.status = "archived"
            else:
                plan.status = "published" if plan.current_version_id else "draft"

    # --- assignments -------------------------------------------------------------------

    async def assign(
        self, ctx: RequestContext, plan_id: uuid.UUID, member_ids: list[uuid.UUID]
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
                await visible_member(s, ctx, mid)
            replaced = 0
            for a in list(
                await s.scalars(
                    select(NutritionAssignment)
                    .where(
                        NutritionAssignment.gym_id == ctx.tenant_id,
                        NutritionAssignment.member_id.in_(unique),
                        NutritionAssignment.ended_at.is_(None),
                    )
                    .with_for_update()
                )
            ):
                a.ended_at, a.end_reason = utcnow(), f"Replaced by {plan.name}"
                replaced += 1
            await s.flush()
            for mid in unique:
                s.add(
                    NutritionAssignment(
                        gym_id=ctx.tenant_id,
                        plan_id=plan.id,
                        version_id=plan.current_version_id,
                        member_id=mid,
                        starts_on=today,
                        assigned_by=ctx.user_id,
                    )
                )
            from app.modules.workouts.service import _tell_members

            await _tell_members(
                s, ctx.tenant_id, unique, "nutrition.plan_assigned", plan, "/m/train/meals"
            )
            return len(unique), replaced

    async def assignments(
        self, ctx: RequestContext, *, member_id: uuid.UUID | None, plan_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            if member_id:
                await visible_member(s, ctx, member_id)
            q = (
                select(
                    NutritionAssignment, NutritionPlan.name, NutritionPlanVersion.version_no, Member
                )
                .join(
                    NutritionPlan,
                    and_(
                        NutritionPlan.id == NutritionAssignment.plan_id,
                        NutritionPlan.gym_id == ctx.tenant_id,
                    ),
                )
                .join(
                    NutritionPlanVersion, NutritionPlanVersion.id == NutritionAssignment.version_id
                )
                .join(
                    Member,
                    and_(
                        Member.id == NutritionAssignment.member_id, Member.gym_id == ctx.tenant_id
                    ),
                )
                .where(NutritionAssignment.gym_id == ctx.tenant_id)
            )
            if member_id:
                q = q.where(NutritionAssignment.member_id == member_id)
            if plan_id:
                q = q.where(NutritionAssignment.plan_id == plan_id)
            if not ctx.has(MEMBERS_READ):
                q = q.where(
                    active_assignment(
                        ctx.tenant_id,
                        ctx.gym_user_id,  # type: ignore[arg-type]
                        NutritionAssignment.member_id,
                    )
                )
            rows = list(
                (await s.execute(q.order_by(NutritionAssignment.created_at.desc()).limit(300)))
                .tuples()
                .all()
            )
            mids = {m.id for *_, m in rows}
            logged = (
                dict(
                    (
                        await s.execute(
                            select(NutritionLog.member_id, func.count())
                            .where(
                                NutritionLog.gym_id == ctx.tenant_id,
                                NutritionLog.member_id.in_(mids),
                                NutritionLog.log_date >= today - timedelta(days=14),
                            )
                            .group_by(NutritionLog.member_id)
                        )
                    )
                    .tuples()
                    .all()
                )
                if mids
                else {}
            )
            return [
                {
                    "id": a.id,
                    "plan_id": a.plan_id,
                    "plan_name": n,
                    "version_id": a.version_id,
                    "version_no": vno,
                    "member_id": m.id,
                    "member_name": m.full_name,
                    "starts_on": a.starts_on,
                    "ended_at": a.ended_at,
                    "end_reason": a.end_reason,
                    "days_logged_last_14": int(logged.get(m.id, 0)) if not a.ended_at else 0,
                }
                for a, n, vno, m in rows
            ]

    async def end_assignment(
        self, ctx: RequestContext, assignment_id: uuid.UUID, reason: str | None
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            a = await s.scalar(
                select(NutritionAssignment)
                .where(
                    NutritionAssignment.id == assignment_id,
                    NutritionAssignment.gym_id == ctx.tenant_id,
                )
                .with_for_update()
            )
            if a is None:
                raise NotFoundError("Assignment not found")
            await visible_member(s, ctx, a.member_id)
            if a.ended_at is not None:
                raise ConflictError(
                    "This assignment has already ended", code="INVALID_STATE_TRANSITION"
                )
            a.ended_at, a.end_reason = utcnow(), reason

    # --- member day ----------------------------------------------------------------------

    async def my_day(self, ctx: RequestContext, day: date | None) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            day = day or today
            if day > today or day < today - timedelta(days=60):
                raise ValidationFailedError("Choose a day within the last 60 days", field="date")
            member = await own_member(s, ctx)
            return await self._day(s, ctx, member, day)

    async def _day(
        self, s: AsyncSession, ctx: RequestContext, member: Member, day: date
    ) -> dict[str, Any]:
        log = await s.scalar(
            select(NutritionLog).where(
                NutritionLog.gym_id == ctx.tenant_id,
                NutritionLog.member_id == member.id,
                NutritionLog.log_date == day,
            )
        )
        version_id = log.version_id if log else None
        plan_name = plan_origin = None
        if version_id is None:
            a = await s.scalar(
                select(NutritionAssignment).where(
                    NutritionAssignment.gym_id == ctx.tenant_id,
                    NutritionAssignment.member_id == member.id,
                    NutritionAssignment.ended_at.is_(None),
                    NutritionAssignment.starts_on <= day,
                )
            )
            version_id = a.version_id if a else None
        doc = None
        if version_id is not None:
            v = await s.get_one(NutritionPlanVersion, version_id)
            nplan = await s.get_one(NutritionPlan, v.plan_id)
            plan_name, plan_origin = nplan.name, nplan.origin
            doc = await self.version_doc(s, v)
        logged: list[dict[str, Any]] = []
        if log is not None:
            lms = list(
                await s.scalars(select(NutritionLogMeal).where(NutritionLogMeal.log_id == log.id))
            )
            items = (
                list(
                    await s.scalars(
                        select(NutritionLogItem).where(
                            NutritionLogItem.log_meal_id.in_([x.id for x in lms])
                        )
                    )
                )
                if lms
                else []
            )
            for lm in lms:
                logged.append(
                    {
                        "meal_id": lm.meal_id,
                        "choice": lm.choice,
                        "option_id": lm.option_id,
                        "portion": lm.portion,
                        "macros": _row_macros(lm),
                        "custom_items": [
                            {
                                "food_id": i.food_id,
                                "food_name": i.food_name,
                                "grams": i.grams,
                                "macros": _row_macros(i),
                            }
                            for i in items
                            if i.log_meal_id == lm.id
                        ],
                    }
                )
        target = await s.scalar(
            select(NutritionTarget).where(
                NutritionTarget.gym_id == ctx.tenant_id, NutritionTarget.member_id == member.id
            )
        )
        return {
            "date": day,
            "plan_name": plan_name,
            "plan_origin": plan_origin,
            "version": doc,
            "logged": logged,
            "eaten": _sum([x["macros"] for x in logged]) if logged else dict(ZERO),
            "planned": doc["day_macros"] if doc else None,
            "targets": target,
        }

    async def log_meal(
        self, ctx: RequestContext, day: date, meal_id: uuid.UUID, body: MealLogIn
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            today = await self._today(s, ctx.tenant_id)
            if day > today or day < today - timedelta(days=7):
                raise ValidationFailedError("You can log today and up to 7 days back", field="date")
            member = await own_member(s, ctx)
            log = await s.scalar(
                select(NutritionLog)
                .where(
                    NutritionLog.gym_id == ctx.tenant_id,
                    NutritionLog.member_id == member.id,
                    NutritionLog.log_date == day,
                )
                .with_for_update()
            )
            if log is None:
                a = await s.scalar(
                    select(NutritionAssignment).where(
                        NutritionAssignment.gym_id == ctx.tenant_id,
                        NutritionAssignment.member_id == member.id,
                        NutritionAssignment.ended_at.is_(None),
                        NutritionAssignment.starts_on <= day,
                    )
                )
                if a is None:
                    raise NotFoundError("You don't have a nutrition plan for this day")
                log = NutritionLog(
                    gym_id=ctx.tenant_id,
                    member_id=member.id,
                    log_date=day,
                    assignment_id=a.id,
                    version_id=a.version_id,
                )
                s.add(log)
                await s.flush()
            meal = await s.scalar(
                select(NutritionMeal).where(
                    NutritionMeal.id == meal_id, NutritionMeal.version_id == log.version_id
                )
            )
            if meal is None:
                raise NotFoundError("That meal isn't part of your plan")
            options = list(
                await s.scalars(
                    select(NutritionMealOption)
                    .where(NutritionMealOption.meal_id == meal.id)
                    .order_by(NutritionMealOption.position)
                )
            )
            portion = float(body.portion)
            option_id: uuid.UUID | None = None
            custom: list[dict[str, Any]] = []
            if body.choice in ("planned", "alternative"):
                if body.choice == "planned":
                    option = options[0]
                else:
                    option = next((o for o in options[1:] if o.id == body.option_id), None)  # type: ignore[assignment]
                    if option is None:
                        raise ValidationFailedError(
                            "Choose one of the approved alternatives", field="option_id"
                        )
                option_id = option.id
                items = list(
                    await s.scalars(
                        select(NutritionOptionItem).where(
                            NutritionOptionItem.option_id == option.id
                        )
                    )
                )
                macros = _scaled(_sum([_row_macros(i) for i in items]), portion)
            elif body.choice == "custom":
                if not body.custom_items:
                    raise ValidationFailedError("Add what you ate", field="custom_items")
                ids = {c.food_id for c in body.custom_items}
                foods = {
                    f.id: f
                    for f in await s.scalars(
                        self.foods_query(ctx.tenant_id).where(
                            Food.id.in_(ids), Food.status == "active"
                        )
                    )
                }
                if set(foods) != ids:
                    raise ValidationFailedError("Some foods weren't found", field="custom_items")
                for c in body.custom_items:
                    f = foods[c.food_id]
                    custom.append(
                        {
                            "food_id": f.id,
                            "food_name": f.name,
                            "grams": c.grams,
                            "macros": _food_macros(f, c.grams),
                        }
                    )
                macros, portion = _sum([c["macros"] for c in custom]), 1.0
            else:
                macros, portion = dict(ZERO), 1.0
            lm = await s.scalar(
                select(NutritionLogMeal)
                .where(NutritionLogMeal.log_id == log.id, NutritionLogMeal.meal_id == meal.id)
                .with_for_update()
            )
            if lm is None:
                lm = NutritionLogMeal(
                    gym_id=ctx.tenant_id,
                    log_id=log.id,
                    meal_id=meal.id,
                    choice=body.choice,
                    updated_at=utcnow(),
                )
                s.add(lm)
                await s.flush()
            else:
                await s.execute(
                    delete(NutritionLogItem).where(NutritionLogItem.log_meal_id == lm.id)
                )
            lm.choice, lm.option_id, lm.portion, lm.completed, lm.updated_at = (
                body.choice,
                option_id,
                Decimal(str(portion)),
                True,
                utcnow(),
            )
            for k in MACRO_KEYS:
                setattr(lm, k, Decimal(str(macros[k])))
            for row in custom:
                s.add(
                    NutritionLogItem(
                        gym_id=ctx.tenant_id,
                        log_meal_id=lm.id,
                        food_id=row["food_id"],
                        food_name=row["food_name"],
                        grams=row["grams"],
                        **{k: Decimal(str(v)) for k, v in row["macros"].items()},
                    )
                )
            await s.flush()
            return await self._day(s, ctx, member, day)

    async def clear_meal(
        self, ctx: RequestContext, day: date, meal_id: uuid.UUID
    ) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            log = await s.scalar(
                select(NutritionLog).where(
                    NutritionLog.gym_id == ctx.tenant_id,
                    NutritionLog.member_id == member.id,
                    NutritionLog.log_date == day,
                )
            )
            if log is not None:
                await s.execute(
                    delete(NutritionLogMeal).where(
                        NutritionLogMeal.log_id == log.id, NutritionLogMeal.meal_id == meal_id
                    )
                )
            return await self._day(s, ctx, member, day)
