"""AI-assisted drafts (ARCHITECTURE §11, ADR-034).

Request (API, synchronous checks) → queue (Celery ``ai``) → build anonymised context + grounded
catalog → provider → schema + domain validation → one repair attempt → a *draft* plan version
with ``origin = ai_assisted`` (or meal-swap suggestions). Nothing reaches a member until a
trainer reviews, edits and publishes it, which records the approval.
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.integrations.ai.base import LLMError, LLMRequest
from app.modules.ai_plans import templates
from app.modules.ai_plans.context import (
    Catalog,
    MemberContext,
    exercise_catalog,
    food_catalog,
    member_context,
    nutrition_targets,
    redact,
)
from app.modules.ai_plans.models import AiGenerationRequest, AiPromptTemplate
from app.modules.ai_plans.schemas import (
    AiAlternatives,
    AiNutritionPlan,
    AiWorkoutPlan,
    MealAlternativesRequest,
    NutritionDraftRequest,
    WorkoutDraftRequest,
)
from app.modules.ai_plans.validate import (
    check_alternatives,
    check_nutrition,
    check_workout,
    fit_alternative_portions,
    fit_nutrition_portions,
    option_macros,
    to_nutrition_doc,
    to_workout_doc,
)
from app.modules.audit import service as audit
from app.modules.members.models import Member
from app.modules.members.permissions import MEMBERS_READ
from app.modules.nutrition.access import visible_member
from app.modules.nutrition.models import Food, NutritionPlan, NutritionPlanVersion
from app.modules.nutrition.service import NutritionService
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import (
    EntitlementService,
    FeatureNotInPlanError,
    enforce_limit,
)
from app.modules.subscriptions.overview import usage_query
from app.modules.tenants.models import Gym
from app.modules.workouts.models import WorkoutPlan, WorkoutPlanVersion
from app.modules.workouts.service import WorkoutService
from app.security.context import RequestContext

logger = structlog.stdlib.get_logger(__name__)

OPEN = ("queued", "running")
STALE_AFTER = timedelta(minutes=30)
MAX_REPAIRS = 2  # portion sizes are fitted server-side; repairs fix food choice
GOAL_LABEL = {
    "strength": "Strength",
    "hypertrophy": "Muscle gain",
    "fat_loss": "Fat loss",
    "endurance": "Endurance",
    "general": "General fitness",
}


class _GenerationError(Exception):
    def __init__(
        self,
        message: str,
        errors: list[str] | None = None,
        stats: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.errors = errors
        self.stats = stats


@dataclass(slots=True)
class _Prepared:
    kind: str
    template: templates.PromptTemplate
    system: str
    prompt: str
    schema: type[BaseModel]
    variables: dict[str, Any]
    catalog: Catalog
    redacted: dict[str, Any]
    member: Member | None
    mc: MemberContext | None
    extra: dict[str, Any] = field(default_factory=dict)


def _lines(entries: list[dict[str, Any]], keys: list[str]) -> str:
    def fmt(v: Any) -> str:
        if isinstance(v, list):
            return ", ".join(map(str, v)) or "-"
        if isinstance(v, float):
            return f"{v:g}"
        return str(v)

    return "\n".join(" | ".join(fmt(e[k]) for k in keys) for e in entries)


EXERCISE_KEYS = ["ref", "name", "category", "primary_muscle", "equipment", "difficulty"]
FOOD_KEYS = [
    "ref",
    "name",
    "category",
    "serving",
    "kcal",
    "protein_g",
    "carbs_g",
    "fat_g",
    "fiber_g",
]


def _pydantic_errors(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors()[:12]:
        loc = ".".join(str(p) for p in e["loc"])
        out.append(f"{loc or 'response'}: {e['msg']}")
    return out


class AiService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    # --- requests (API) --------------------------------------------------------------------

    async def usage(self, ctx: RequestContext) -> dict[str, Any]:
        ents = await EntitlementService(self.res).get(ctx.tenant_id)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = usage_query(ctx.tenant_id, F.AI_GENERATIONS_MONTHLY)
            used = int(await s.scalar(q) or 0) if q is not None else 0
        return {
            "used_this_month": used,
            "limit": ents.limit(F.AI_GENERATIONS_MONTHLY.value),
            "available": ents.enabled(F.AI_PLANS.value)
            and self.res.settings.ai_provider != "disabled",
            "provider": self.res.settings.ai_provider,
        }

    async def request_workout(self, ctx: RequestContext, body: WorkoutDraftRequest) -> uuid.UUID:
        async def precheck(s: AsyncSession) -> None:
            await exercise_catalog(s, ctx.tenant_id, body.equipment, body.level)

        return await self._create(ctx, "workout", body.member_id, body, F.WORKOUTS, precheck)

    async def request_nutrition(
        self, ctx: RequestContext, body: NutritionDraftRequest
    ) -> uuid.UUID:
        async def precheck(s: AsyncSession) -> None:
            gym = await s.get_one(Gym, ctx.tenant_id)
            member = await visible_member(s, ctx, body.member_id)
            mc = await member_context(s, ctx.tenant_id, member, local_today(gym.timezone))
            await nutrition_targets(s, ctx.tenant_id, member.id, mc)
            await food_catalog(s, ctx.tenant_id, mc.diet, mc.exclusions)

        return await self._create(ctx, "nutrition", body.member_id, body, F.NUTRITION, precheck)

    async def request_alternatives(
        self, ctx: RequestContext, body: MealAlternativesRequest
    ) -> uuid.UUID:
        async def precheck(s: AsyncSession) -> None:
            ids = {i.food_id for i in body.items}
            found = await s.scalar(
                select(func.count()).where(
                    Food.id.in_(ids), (Food.gym_id.is_(None)) | (Food.gym_id == ctx.tenant_id)
                )
            )
            if found != len(ids):
                raise ValidationFailedError("Some foods weren't found", field="items")

        return await self._create(ctx, "alternatives", body.member_id, body, F.NUTRITION, precheck)

    async def _create(
        self,
        ctx: RequestContext,
        kind: str,
        member_id: uuid.UUID | None,
        body: BaseModel,
        feature: F,
        precheck: Any,
        *,
        self_service: bool = False,
    ) -> uuid.UUID:
        """``self_service``: a member asking for their own plans (onboarding). The caller has
        already resolved the member from the token, and the per-user busy limit doesn't apply
        because onboarding queues a workout and a meal plan together."""
        settings = self.res.settings
        if settings.ai_provider == "disabled":
            raise ConflictError("AI drafts aren't set up on this server yet", code="AI_UNAVAILABLE")
        ents = await EntitlementService(self.res).get(ctx.tenant_id)
        if not ents.enabled(feature.value):
            raise FeatureNotInPlanError(feature.value)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            if member_id is not None and not self_service:
                await visible_member(s, ctx, member_id)
            open_count = await s.scalar(
                select(func.count()).where(
                    AiGenerationRequest.gym_id == ctx.tenant_id,
                    AiGenerationRequest.requested_by == ctx.user_id,
                    AiGenerationRequest.status.in_(OPEN),
                    AiGenerationRequest.created_at > utcnow() - STALE_AFTER,
                )
            )
            if not self_service and (open_count or 0) >= settings.ai_max_in_flight_per_user:
                raise ConflictError(
                    "You already have drafts being prepared. Wait for them to finish.",
                    code="AI_BUSY",
                )
            await precheck(s)
            q = usage_query(ctx.tenant_id, F.AI_GENERATIONS_MONTHLY)
            if q is not None:
                await enforce_limit(s, ents, F.AI_GENERATIONS_MONTHLY, q)
            req = AiGenerationRequest(
                gym_id=ctx.tenant_id,
                kind=kind,
                member_id=member_id,
                requested_by=ctx.user_id,
                requested_by_gym_user=ctx.gym_user_id,
                params=body.model_dump(mode="json"),
                provider=self.res.ai.name,
                status="queued",
                attempts=0,
            )
            s.add(req)
            await s.flush()
            await audit.record(
                s,
                "ai.requested",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="ai_generation_request",
                entity_id=req.id,
                changes={
                    "kind": kind,
                    "member_id": str(member_id) if member_id else None,
                    "self_service": self_service,
                },
                ip=ctx.ip,
            )
            request_id = req.id
        await self._enqueue(ctx.tenant_id, request_id)
        return request_id

    async def _enqueue(self, gym_id: uuid.UUID, request_id: uuid.UUID) -> None:
        from app.background_tasks.celery_app import celery_app

        try:
            await asyncio.to_thread(
                celery_app.send_task,
                "ai.generate",
                args=[str(request_id), str(gym_id)],
                queue="ai",
            )
        except Exception:
            logger.exception("ai_enqueue_failed", request_id=str(request_id))
            await self._fail(gym_id, request_id, "Couldn't queue the request. Try again.")

    # --- reading ---------------------------------------------------------------------------

    def _visible(self, ctx: RequestContext) -> Any:
        q = select(AiGenerationRequest).where(AiGenerationRequest.gym_id == ctx.tenant_id)
        if not ctx.has(MEMBERS_READ):  # trainers see their own requests only
            q = q.where(AiGenerationRequest.requested_by == ctx.user_id)
        return q

    async def get(self, ctx: RequestContext, request_id: uuid.UUID) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            req = await s.scalar(self._visible(ctx).where(AiGenerationRequest.id == request_id))
            if req is None:
                raise NotFoundError("Request not found")
            return (await self._out(s, [req]))[0]

    async def list_requests(
        self, ctx: RequestContext, member_id: uuid.UUID | None, limit: int
    ) -> list[dict[str, Any]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            q = self._visible(ctx)
            if member_id:
                q = q.where(AiGenerationRequest.member_id == member_id)
            rows = list(
                await s.scalars(q.order_by(AiGenerationRequest.created_at.desc()).limit(limit))
            )
            return await self._out(s, rows)

    async def _out(self, s: AsyncSession, rows: list[AiGenerationRequest]) -> list[dict[str, Any]]:
        member_ids = {r.member_id for r in rows if r.member_id}
        names: dict[uuid.UUID, str] = {}
        if member_ids:
            for mid, first, last in (
                (
                    await s.execute(
                        select(Member.id, Member.first_name, Member.last_name).where(
                            Member.id.in_(member_ids)
                        )
                    )
                )
                .tuples()
                .all()
            ):
                names[mid] = f"{first} {last or ''}".strip()
        tpl_ids = {r.template_id for r in rows if r.template_id}
        labels: dict[uuid.UUID, str] = {}
        if tpl_ids:
            for tid, key, version in (
                (
                    await s.execute(
                        select(
                            AiPromptTemplate.id, AiPromptTemplate.key, AiPromptTemplate.version
                        ).where(AiPromptTemplate.id.in_(tpl_ids))
                    )
                )
                .tuples()
                .all()
            ):
                labels[tid] = f"{key}.v{version}"
        return [
            {
                "id": r.id,
                "kind": r.kind,
                "status": r.status,
                "member_id": r.member_id,
                "member_name": names.get(r.member_id) if r.member_id else None,
                "params": r.params,
                "provider": r.provider,
                "model": r.model,
                "template": labels.get(r.template_id) if r.template_id else None,
                "attempts": r.attempts,
                "error": r.error,
                "validation_errors": r.validation_errors,
                "tokens_in": r.tokens_in,
                "tokens_out": r.tokens_out,
                "latency_ms": r.latency_ms,
                "created_plan_id": r.created_plan_id,
                "suggestions": (r.output or {}).get("suggestions")
                if r.kind == "alternatives"
                else None,
                "created_at": r.created_at,
                "finished_at": r.finished_at,
            }
            for r in rows
        ]

    # --- generation (worker) ---------------------------------------------------------------

    async def run(self, request_id: uuid.UUID, gym_id: uuid.UUID) -> str:
        async with self.res.db.tenant_transaction(gym_id) as s:
            req = await s.scalar(
                select(AiGenerationRequest)
                .where(AiGenerationRequest.id == request_id, AiGenerationRequest.gym_id == gym_id)
                .with_for_update(skip_locked=True)
            )
            if req is None or req.status != "queued":
                return "skipped"
            req.status, req.started_at = "running", utcnow()
            kind, params, member_id = req.kind, dict(req.params), req.member_id
            requested_by = req.requested_by
        try:
            prepared = await self._prepare(gym_id, kind, params, member_id)
            template_id = await templates.register(self.res.db, prepared.template)
            await self._set(
                gym_id, request_id, template_id=template_id, input_redacted=prepared.redacted
            )
            parsed, raw, stats = await self._generate(prepared)
            await self._finish(gym_id, request_id, requested_by, prepared, parsed, raw, stats)
            return "succeeded"
        except _GenerationError as exc:
            await self._fail(gym_id, request_id, str(exc), exc.errors, exc.stats)
        except ValidationFailedError as exc:
            await self._fail(gym_id, request_id, exc.detail)
        except Exception:
            logger.exception("ai_generation_crashed", request_id=str(request_id))
            await self._fail(gym_id, request_id, "Something went wrong while preparing the draft.")
        return "failed"

    async def _prepare(
        self, gym_id: uuid.UUID, kind: str, params: dict[str, Any], member_id: uuid.UUID | None
    ) -> _Prepared:
        tpl = templates.load(kind)
        async with self.res.db.tenant_transaction(gym_id) as s:
            gym = await s.get_one(Gym, gym_id)
            today = local_today(gym.timezone)
            member: Member | None = None
            mc: MemberContext | None = None
            if member_id is not None:
                member = await s.scalar(
                    select(Member).where(
                        Member.id == member_id,
                        Member.gym_id == gym_id,
                        Member.deleted_at.is_(None),
                    )
                )
                if member is None:
                    raise _GenerationError("The member no longer exists")
                mc = await member_context(s, gym_id, member, today)

            if kind == "workout":
                w = WorkoutDraftRequest.model_validate(params)
                catalog = await exercise_catalog(s, gym_id, w.equipment, w.level)
                request = {
                    "goal": GOAL_LABEL[w.goal],
                    "experience_level": w.level,
                    "days_per_week": w.days_per_week,
                    "session_minutes": w.session_minutes,
                    "equipment": w.equipment or "fully equipped gym",
                    "coach_notes": redact(w.focus, member),
                }
                assert mc is not None
                return _Prepared(
                    kind=kind,
                    template=tpl,
                    system=tpl.system,
                    prompt=tpl.render(
                        member=templates.compact(mc.profile),
                        request=templates.compact(request),
                        catalog=_lines(catalog.entries, EXERCISE_KEYS),
                    ),
                    schema=AiWorkoutPlan,
                    variables={
                        "catalog": catalog.entries,
                        "days_per_week": w.days_per_week,
                        "session_minutes": w.session_minutes,
                    },
                    catalog=catalog,
                    redacted={
                        "member": mc.profile,
                        "request": request,
                        "catalog_size": len(catalog.entries),
                    },
                    member=member,
                    mc=mc,
                    extra={"params": w},
                )

            if kind == "nutrition":
                n = NutritionDraftRequest.model_validate(params)
                assert member is not None and mc is not None
                kcal, protein = await nutrition_targets(s, gym_id, member.id, mc)
                catalog = await food_catalog(s, gym_id, mc.diet, mc.exclusions)
                request = {
                    "calorie_target_kcal": kcal,
                    "protein_target_g": protein,
                    "meals_per_day": n.meals_per_day,
                    "alternatives_per_meal": n.alternatives_per_meal,
                    "cuisine": n.cuisine or "Indian home cooking",
                    "coach_notes": redact(n.notes, member),
                }
                return _Prepared(
                    kind=kind,
                    template=tpl,
                    system=tpl.system,
                    prompt=tpl.render(
                        member=templates.compact(mc.profile),
                        request=templates.compact(request),
                        catalog=_lines(catalog.entries, FOOD_KEYS),
                    ),
                    schema=AiNutritionPlan,
                    variables={
                        "catalog": catalog.entries,
                        "meals_per_day": n.meals_per_day,
                        "alternatives_per_meal": n.alternatives_per_meal,
                        "kcal_target": kcal,
                        "protein_target_g": protein,
                    },
                    catalog=catalog,
                    redacted={
                        "member": mc.profile,
                        "request": request,
                        "catalog_size": len(catalog.entries),
                    },
                    member=member,
                    mc=mc,
                    extra={"params": n, "kcal": kcal, "protein": protein},
                )

            a = MealAlternativesRequest.model_validate(params)
            diet = a.diet or (mc.diet if mc else None)
            catalog = await food_catalog(s, gym_id, diet, mc.exclusions if mc else [])
            ids = [i.food_id for i in a.items]
            src = {
                f.id: f
                for f in await s.scalars(
                    select(Food).where(
                        Food.id.in_(ids), (Food.gym_id.is_(None)) | (Food.gym_id == gym_id)
                    )
                )
            }
            if len(src) != len(set(ids)):
                raise _GenerationError("Some foods in the meal weren't found")
            items = [(src[i.food_id], float(i.grams)) for i in a.items]
            src_kcal, src_protein = option_macros(items)
            original = {
                "meal": a.meal_name,
                "items": [{"food": f.name, "grams": g} for f, g in items],
                "kcal": round(src_kcal),
                "protein_g": round(src_protein),
            }
            request = {
                "count": a.count,
                "dietary_preference": diet,
                "avoid": mc.exclusions if mc else [],
                "coach_notes": redact(a.notes, member),
            }
            return _Prepared(
                kind=kind,
                template=tpl,
                system=tpl.system,
                prompt=tpl.render(
                    original=templates.compact(original),
                    request=templates.compact(request),
                    catalog=_lines(catalog.entries, FOOD_KEYS),
                ),
                schema=AiAlternatives,
                variables={
                    "catalog": catalog.entries,
                    "kcal": src_kcal,
                    "protein_g": src_protein,
                    "count": a.count,
                },
                catalog=catalog,
                redacted={
                    "original": original,
                    "request": request,
                    "catalog_size": len(catalog.entries),
                },
                member=member,
                mc=mc,
                extra={"params": a, "kcal": src_kcal, "protein": src_protein, "src_ids": set(src)},
            )

    @staticmethod
    def _fit(p: _Prepared, parsed: BaseModel) -> BaseModel:
        """Deterministic portion sizing (see validate.fit_nutrition_portions)."""
        if isinstance(parsed, AiNutritionPlan):
            return fit_nutrition_portions(parsed, p.catalog.by_ref, p.extra["kcal"])
        if isinstance(parsed, AiAlternatives):
            return fit_alternative_portions(
                parsed, p.catalog.by_ref, p.extra["kcal"], p.extra["protein"]
            )
        return parsed

    def _check(self, p: _Prepared, parsed: BaseModel) -> list[str]:
        by_ref = p.catalog.by_ref
        if p.kind == "workout":
            assert isinstance(parsed, AiWorkoutPlan)
            return check_workout(parsed, p.extra["params"], by_ref)
        if p.kind == "nutrition":
            assert isinstance(parsed, AiNutritionPlan)
            return check_nutrition(
                parsed, p.extra["params"], by_ref, p.extra["kcal"], p.extra["protein"]
            )
        assert isinstance(parsed, AiAlternatives)
        return check_alternatives(
            parsed,
            p.extra["params"].count,
            by_ref,
            p.extra["kcal"],
            p.extra["protein"],
            p.extra["src_ids"],
        )

    async def _generate(self, p: _Prepared) -> tuple[BaseModel, Any, dict[str, Any]]:
        stats: dict[str, Any] = {
            "attempts": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "latency_ms": 0,
            "model": None,
        }
        prompt, transient_retry_used, repairs = p.prompt, False, 0
        schema = templates.json_schema(p.schema)
        last_raw: Any = None
        while True:
            stats["attempts"] += 1
            started = time.monotonic()
            try:
                result = await self.res.ai.generate_structured(
                    LLMRequest(
                        task=p.kind,
                        system=p.system,
                        prompt=prompt,
                        json_schema=schema,
                        variables=p.variables,
                        temperature=self.res.settings.ai_temperature,
                    )
                )
            except LLMError as exc:
                stats["latency_ms"] += int((time.monotonic() - started) * 1000)
                if exc.retryable and not transient_retry_used:
                    transient_retry_used = True
                    await asyncio.sleep(3)
                    continue
                raise _GenerationError(str(exc), stats=stats) from exc
            stats["latency_ms"] += int((time.monotonic() - started) * 1000)
            stats["model"] = result.model
            stats["tokens_in"] += result.tokens_in or 0
            stats["tokens_out"] += result.tokens_out or 0
            errors: list[str]
            try:
                parsed = self._fit(p, p.schema.model_validate_json(result.text))
                last_raw = parsed.model_dump(mode="json")
                errors = self._check(p, parsed)
            except ValidationError as exc:
                errors = _pydantic_errors(exc)
                last_raw = {"unparsed": result.text[:4000]}
            if not errors:
                return parsed, last_raw, stats
            if repairs >= MAX_REPAIRS:
                stats["raw"] = last_raw
                raise _GenerationError(
                    "The draft didn't pass the safety and accuracy checks. "
                    "Try again, or adjust the request.",
                    errors,
                    stats,
                )
            repairs += 1
            prompt = (
                f"{p.prompt}\n\nYour previous answer:\n{result.text[:8000]}\n\n"
                "It has these problems:\n- "
                + "\n- ".join(errors[:15])
                + "\n\nReturn a corrected, complete answer as JSON matching the schema."
            )

    async def _finish(
        self,
        gym_id: uuid.UUID,
        request_id: uuid.UUID,
        requested_by: uuid.UUID | None,
        p: _Prepared,
        parsed: BaseModel,
        raw: Any,
        stats: dict[str, Any],
    ) -> None:
        by_ref = p.catalog.by_ref
        async with self.res.db.tenant_transaction(gym_id) as s:
            req = await s.get_one(AiGenerationRequest, request_id)
            self_service = await _is_member_request(s, req)
            delivered = False
            plan_id = version_id = None
            output: dict[str, Any] = {"raw": raw}
            if p.kind == "workout":
                assert isinstance(parsed, AiWorkoutPlan) and p.member is not None
                w: WorkoutDraftRequest = p.extra["params"]
                plan = WorkoutPlan(
                    gym_id=gym_id,
                    name=w.name or f"{p.member.first_name}'s {GOAL_LABEL[w.goal].lower()} plan",
                    description=None,
                    goal=w.goal,
                    level=w.level,
                    kind="member",
                    member_id=p.member.id,
                    status="draft",
                    origin="ai_assisted",
                    created_by=requested_by,
                )
                s.add(plan)
                await s.flush()
                wv = WorkoutPlanVersion(
                    gym_id=gym_id,
                    plan_id=plan.id,
                    version_no=1,
                    status="draft",
                    author_id=requested_by,
                    change_note="AI-assisted draft",
                )
                s.add(wv)
                await s.flush()
                await WorkoutService(self.res)._write_doc(s, wv, to_workout_doc(parsed, by_ref))
                plan_id, version_id = plan.id, wv.id
                if self_service:
                    delivered = await _deliver_to_member(s, gym_id, "workout", plan, wv)
            elif p.kind == "nutrition":
                assert isinstance(parsed, AiNutritionPlan) and p.member is not None
                n: NutritionDraftRequest = p.extra["params"]
                nplan = NutritionPlan(
                    gym_id=gym_id,
                    name=n.name or f"{p.member.first_name}'s meal plan",
                    description=None,
                    diet=p.mc.diet if p.mc else None,
                    kind="member",
                    member_id=p.member.id,
                    status="draft",
                    origin="ai_assisted",
                    created_by=requested_by,
                )
                s.add(nplan)
                await s.flush()
                nv = NutritionPlanVersion(
                    gym_id=gym_id,
                    plan_id=nplan.id,
                    version_no=1,
                    status="draft",
                    author_id=requested_by,
                    change_note="AI-assisted draft",
                )
                s.add(nv)
                await s.flush()
                await NutritionService(self.res)._write_doc(
                    s, nv, to_nutrition_doc(parsed, by_ref, p.extra["kcal"], p.extra["protein"])
                )
                plan_id, version_id = nplan.id, nv.id
                if self_service:
                    delivered = await _deliver_to_member(s, gym_id, "nutrition", nplan, nv)
            else:
                assert isinstance(parsed, AiAlternatives)
                suggestions = []
                for o in parsed.alternatives:
                    items = [(by_ref[i.ref], float(i.grams)) for i in o.items]
                    kcal, protein = option_macros(items)
                    suggestions.append(
                        {
                            "label": o.label,
                            "items": [
                                {
                                    "food_id": str(f.id),
                                    "food_name": f.name,
                                    "grams": str(Decimal(str(g))),
                                    "kcal": round(float(f.kcal) * g / 100, 1),
                                    "protein_g": round(float(f.protein_g) * g / 100, 1),
                                    "carbs_g": round(float(f.carbs_g) * g / 100, 1),
                                    "fat_g": round(float(f.fat_g) * g / 100, 1),
                                    "fiber_g": round(float(f.fiber_g) * g / 100, 1),
                                }
                                for f, g in items
                            ],
                            "kcal": round(kcal, 1),
                            "protein_g": round(protein, 1),
                        }
                    )
                output["suggestions"] = suggestions
            if self_service:
                output["delivered"] = delivered
            req.status, req.finished_at = "succeeded", utcnow()
            req.output, req.validation_errors, req.error = output, None, None
            req.created_plan_id, req.created_plan_version_id = plan_id, version_id
            req.model, req.attempts = stats["model"], stats["attempts"]
            req.tokens_in, req.tokens_out = stats["tokens_in"] or None, stats["tokens_out"] or None
            req.latency_ms = stats["latency_ms"]
            await audit.record(
                s,
                "ai.draft_created",
                gym_id=gym_id,
                actor_user_id=requested_by,
                entity_type="ai_generation_request",
                entity_id=request_id,
                changes={
                    "kind": p.kind,
                    "plan_id": str(plan_id) if plan_id else None,
                    "model": stats["model"],
                },
            )
            if self_service:
                if delivered:
                    await _tell_member_ready(s, req, plan_id)
            else:
                await _tell_requester(
                    s, req, "is ready. Review it before assigning.", plan_id=plan_id
                )

    async def _set(self, gym_id: uuid.UUID, request_id: uuid.UUID, **values: Any) -> None:
        async with self.res.db.tenant_transaction(gym_id) as s:
            await s.execute(
                update(AiGenerationRequest)
                .where(AiGenerationRequest.id == request_id, AiGenerationRequest.gym_id == gym_id)
                .values(**values)
            )

    async def _fail(
        self,
        gym_id: uuid.UUID,
        request_id: uuid.UUID,
        message: str,
        errors: list[str] | None = None,
        stats: dict[str, Any] | None = None,
    ) -> None:
        """Failed requests keep their usage stats (they still cost tokens)."""
        values: dict[str, Any] = {
            "status": "failed",
            "finished_at": utcnow(),
            "error": message[:1000],
            "validation_errors": errors,
        }
        if stats:
            values.update(
                attempts=stats.get("attempts", 0),
                model=stats.get("model"),
                tokens_in=stats.get("tokens_in") or None,
                tokens_out=stats.get("tokens_out") or None,
                latency_ms=stats.get("latency_ms"),
                output={"raw": stats.get("raw")},
            )
        await self._set(gym_id, request_id, **values)
        async with self.res.db.tenant_transaction(gym_id) as s:
            req = await s.get_one(AiGenerationRequest, request_id)
            if not await _is_member_request(s, req):  # members see failures in the app
                await _tell_requester(s, req, f"failed: {message[:200]}", plan_id=None)

    # --- maintenance (beat) ----------------------------------------------------------------

    async def maintain_gym(self, gym_id: uuid.UUID) -> dict[str, int]:
        now = utcnow()
        cutoff = now - timedelta(days=self.res.settings.ai_payload_retention_days)
        async with self.res.db.tenant_transaction(gym_id) as s:
            stale = await s.execute(
                update(AiGenerationRequest)
                .where(
                    AiGenerationRequest.gym_id == gym_id,
                    AiGenerationRequest.status.in_(OPEN),
                    AiGenerationRequest.created_at < now - STALE_AFTER,
                )
                .values(
                    status="failed", finished_at=now, error="Timed out waiting for the AI service"
                )
            )
            purged = await s.execute(
                update(AiGenerationRequest)
                .where(
                    AiGenerationRequest.gym_id == gym_id,
                    AiGenerationRequest.created_at < cutoff,
                    AiGenerationRequest.payload_purged_at.is_(None),
                )
                .values(input_redacted=None, output=None, payload_purged_at=now)
            )
        return {"stale": stale.rowcount or 0, "purged": purged.rowcount or 0}  # type: ignore[attr-defined]


async def _tell_requester(
    s: AsyncSession, req: AiGenerationRequest, outcome: str, *, plan_id: uuid.UUID | None
) -> None:
    """Tell whoever asked for the draft that it finished (ADR-039)."""
    from app.modules.notifications.service import notify
    from app.modules.tenants.models import GymUser

    if req.requested_by is None:
        return
    kind = await s.scalar(select(GymUser.kind).where(GymUser.id == req.requested_by_gym_user))
    base = "/trainer" if kind == "trainer" else "/gym"
    section = "workouts" if req.kind == "workout" else "nutrition"
    href = f"{base}/{section}/{plan_id}" if plan_id else f"{base}/{section}"
    member_name = "a member"
    if req.member_id is not None:
        member = await s.get(Member, req.member_id)
        if member is not None:
            member_name = member.full_name
    await notify(
        s,
        gym_id=req.gym_id,
        user_id=req.requested_by,
        type="ai.draft_ready",
        variables={"kind": req.kind, "member_name": member_name, "outcome": outcome},
        data={"request_id": str(req.id), "href": href},
        dedupe_key=f"ai:{req.id}",
    )


async def _is_member_request(s: AsyncSession, req: AiGenerationRequest) -> bool:
    from app.modules.tenants.models import GymUser

    if req.requested_by_gym_user is None:
        return False
    kind = await s.scalar(select(GymUser.kind).where(GymUser.id == req.requested_by_gym_user))
    return kind == "member"


async def _deliver_to_member(
    s: AsyncSession, gym_id: uuid.UUID, kind: str, plan: Any, version: Any
) -> bool:
    """Publish and assign a member's onboarding plan when the gym allows it.

    The draft stays for a trainer to review when the gym asks for review, or when a trainer has
    given the member a plan of this kind (never replace a coach's plan). A plan the member
    generated earlier (e.g. before changing their diet) is replaced.
    Grounding, schema and safety checks have already passed by this point.
    """
    from app.modules.nutrition.models import NutritionAssignment
    from app.modules.tenants.settings import load_settings
    from app.modules.workouts.models import WorkoutAssignment

    gym = await s.get_one(Gym, gym_id)
    if load_settings(gym.settings).member_ai_plans != "auto_publish":
        return False
    assignment: Any = WorkoutAssignment if kind == "workout" else NutritionAssignment
    plan_model: Any = WorkoutPlan if kind == "workout" else NutritionPlan
    active = (
        await s.execute(
            select(assignment, plan_model.origin, plan_model.created_by)
            .join(plan_model, plan_model.id == assignment.plan_id)
            .where(
                assignment.gym_id == gym_id,
                assignment.member_id == plan.member_id,
                assignment.ended_at.is_(None),
            )
            .with_for_update(of=assignment)
        )
    ).all()
    if any(origin != "ai_assisted" or by != plan.created_by for _, origin, by in active):
        return False
    today = local_today(gym.timezone)
    for a, _, _ in active:
        a.ended_at, a.end_reason = utcnow(), "Replaced by the member's new plan"
        if kind == "workout":
            a.ends_on = max(today, a.starts_on)
    version.status, version.published_at, version.published_by = "published", utcnow(), None
    version.change_note = "Generated from the member's goals"
    plan.current_version_id, plan.status = version.id, "published"
    await s.flush()
    s.add(
        assignment(
            gym_id=gym_id,
            plan_id=plan.id,
            version_id=version.id,
            member_id=plan.member_id,
            starts_on=today,
            assigned_by=None,
        )
    )
    await audit.record(
        s,
        "ai_plan.auto_published",
        gym_id=gym_id,
        actor_user_id=None,
        entity_type=f"{kind}_plan",
        entity_id=plan.id,
        changes={"member_id": str(plan.member_id), "version": version.version_no},
    )
    return True


async def _tell_member_ready(
    s: AsyncSession, req: AiGenerationRequest, plan_id: uuid.UUID | None
) -> None:
    from app.modules.notifications.service import notify_member

    if req.member_id is None or plan_id is None:
        return
    model: Any = WorkoutPlan if req.kind == "workout" else NutritionPlan
    plan = await s.get(model, plan_id)
    await notify_member(
        s,
        gym_id=req.gym_id,
        member_id=req.member_id,
        type="ai.member_plan_ready",
        variables={
            "kind": "workout" if req.kind == "workout" else "meal",
            "plan_name": plan.name if plan else "Your plan",
        },
        data={
            "plan_id": str(plan_id),
            "href": "/m/train" if req.kind == "workout" else "/m/train/meals",
        },
        dedupe_key=f"ai:{req.id}",
    )
