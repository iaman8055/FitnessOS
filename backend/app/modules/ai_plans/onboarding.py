"""Personal plans for a member on first opening the app.

The member answers a short questionnaire (goal, experience, schedule, body measurements, diet).
Their answers are saved to the fitness profile and body metrics, then a workout plan and a meal
plan are queued through the same grounded, validated AI pipeline that trainers use. Depending on
the gym's ``member_ai_plans`` setting the finished plans are published and assigned to the
member straight away, or wait as drafts for a trainer to review (see service._deliver_to_member).
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import AppError, ConflictError, ValidationFailedError
from app.core.resources import Resources
from app.modules.ai_plans.context import (
    exercise_catalog,
    food_catalog,
    member_context,
    nutrition_targets,
)
from app.modules.ai_plans.models import AiGenerationRequest
from app.modules.ai_plans.schemas import NutritionDraftRequest, WorkoutDraftRequest
from app.modules.ai_plans.service import OPEN, AiService
from app.modules.members.models import Member
from app.modules.nutrition.access import own_member
from app.modules.nutrition.models import (
    BodyMetric,
    MemberFitnessProfile,
    NutritionAssignment,
    NutritionPlan,
)
from app.modules.nutrition.progress import ProgressService
from app.modules.nutrition.schemas import (
    Activity,
    BodyMetricIn,
    Diet,
    FitnessProfileIn,
    MedicalFlag,
)
from app.modules.subscriptions.catalog import F
from app.modules.subscriptions.entitlements import EntitlementService
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import load_settings
from app.modules.workouts.models import WorkoutAssignment, WorkoutPlan
from app.schemas import StrictModel
from app.security.context import RequestContext

Kind = Literal["workout", "nutrition"]
MainGoal = Literal["lose_fat", "build_muscle", "get_stronger", "improve_endurance", "stay_fit"]
TrainingPlace = Literal["gym", "home", "bodyweight"]

# Main goal → (fitness profile goal used for calorie targets, workout goal).
GOALS: dict[str, tuple[str, str]] = {
    "lose_fat": ("fat_loss", "fat_loss"),
    "build_muscle": ("muscle_gain", "hypertrophy"),
    "get_stronger": ("maintenance", "strength"),
    "improve_endurance": ("maintenance", "endurance"),
    "stay_fit": ("maintenance", "general"),
}
EQUIPMENT: dict[str, list[str]] = {
    "gym": [],  # empty = fully equipped gym
    "home": ["dumbbells", "bench", "resistance band", "jump rope"],
    "bodyweight": ["bodyweight"],
}
KIND_LABEL = {"workout": "workout plan", "nutrition": "meal plan"}
# Meal plans a member can generate for themselves in any 7 days. The onboarding plan counts,
# so a member can correct their answers once right after setting up.
DIET_CHANGES_PER_WEEK = 2
DIET_WINDOW = timedelta(days=7)


class MemberOnboardingIn(StrictModel):
    goal: MainGoal
    level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    days_per_week: int = Field(default=3, ge=1, le=7)
    session_minutes: int = Field(default=60, ge=20, le=150)
    training_place: TrainingPlace = "gym"
    date_of_birth: date | None = Field(
        default=None, description="Needed when the gym hasn't recorded it"
    )
    sex: Literal["female", "male", "other"] | None = Field(
        default=None, description="Needed when the gym hasn't recorded it"
    )
    height_cm: Decimal = Field(ge=100, le=250, decimal_places=1)
    weight_kg: Decimal = Field(ge=20, le=350, decimal_places=1)
    activity_level: Activity = "light"
    dietary_preference: Diet = "non_veg"
    food_restrictions: list[str] = Field(default_factory=list, max_length=20)
    allergies: list[str] = Field(default_factory=list, max_length=20)
    medical_flags: list[MedicalFlag] = Field(default_factory=list, max_length=11)
    health_data_consent: bool = False
    meals_per_day: int = Field(default=4, ge=3, le=6)
    cuisine: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(
        default=None,
        max_length=500,
        description="Injuries, preferences or anything the coach should know",
    )

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is not None and not (date(1900, 1, 1) <= v <= date.today()):
            raise ValueError("Enter a real date of birth")
        return v


class OnboardingPlanOut(BaseModel):
    status: Literal["none", "queued", "running", "succeeded", "failed", "unavailable"]
    delivered: bool = Field(
        default=False, description="Published and assigned to the member (else awaiting review)"
    )
    plan_name: str | None = None
    error: str | None = None


class OnboardingPrefill(BaseModel):
    date_of_birth: date | None
    sex: str | None
    height_cm: Decimal | None
    weight_kg: Decimal | None
    activity_level: str | None
    dietary_preference: str | None
    food_restrictions: list[str]
    allergies: list[str]


class DietChangeIn(StrictModel):
    """New food preferences; the member's meal plan is rebuilt from them."""

    dietary_preference: Diet
    food_restrictions: list[str] = Field(default_factory=list, max_length=20)
    allergies: list[str] = Field(default_factory=list, max_length=20)
    meals_per_day: int = Field(default=4, ge=3, le=6)
    cuisine: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=500)


class DietPrefs(BaseModel):
    dietary_preference: str | None
    food_restrictions: list[str]
    allergies: list[str]
    meals_per_day: int
    cuisine: str | None


class DietChangeOut(BaseModel):
    allowed: bool
    blocked_by: Literal["unavailable", "setup", "trainer", "busy", "limit"] | None = Field(
        default=None,
        description="unavailable: not offered; setup: answer the questionnaire first; trainer: "
        "the meal plan is the trainer's; busy: a plan is being built; limit: weekly limit",
    )
    reason: str | None = None
    next_on: date | None = Field(default=None, description="When blocked_by=limit")
    current: DietPrefs


class OnboardingStatusOut(BaseModel):
    available: bool = Field(description="The gym offers generated plans and the server has AI")
    needs_onboarding: bool = Field(
        description="Show the questionnaire: plans can be generated and none were requested yet"
    )
    review_required: bool = Field(
        description="Plans wait for a trainer before the member sees them"
    )
    kinds: list[Kind] = Field(description="Plans that can be generated for this member")
    workout: OnboardingPlanOut
    nutrition: OnboardingPlanOut
    prefill: OnboardingPrefill
    diet: DietChangeOut
    skipped: dict[str, str] = Field(
        default_factory=dict, description="Plans not requested (with the reason), on submit only"
    )


class MemberOnboardingService:
    def __init__(self, res: Resources) -> None:
        self.res = res
        self.ai = AiService(res)

    # --- reading -----------------------------------------------------------------------

    async def _offer(self, ctx: RequestContext) -> tuple[bool, bool, set[str]]:
        """(available, review_required, kinds the plan includes)."""
        ents = await EntitlementService(self.res).get(ctx.tenant_id)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            mode = load_settings(gym.settings).member_ai_plans
        available = (
            mode != "off"
            and self.res.settings.ai_provider != "disabled"
            and ents.enabled(F.AI_PLANS.value)
        )
        kinds = set()
        if ents.enabled(F.WORKOUTS.value):
            kinds.add("workout")
        if ents.enabled(F.NUTRITION.value):
            kinds.add("nutrition")
        return available and bool(kinds), mode == "trainer_review", kinds

    @staticmethod
    async def _latest(
        s: AsyncSession, ctx: RequestContext, member: Member
    ) -> dict[str, AiGenerationRequest]:
        """The member's most recent own request per kind."""
        rows = await s.scalars(
            select(AiGenerationRequest)
            .where(
                AiGenerationRequest.gym_id == ctx.tenant_id,
                AiGenerationRequest.member_id == member.id,
                AiGenerationRequest.requested_by_gym_user == ctx.gym_user_id,
                AiGenerationRequest.kind.in_(("workout", "nutrition")),
            )
            .order_by(AiGenerationRequest.created_at.desc())
        )
        out: dict[str, AiGenerationRequest] = {}
        for r in rows:
            out.setdefault(r.kind, r)
        return out

    @staticmethod
    async def _has_plan(s: AsyncSession, ctx: RequestContext, member: Member, kind: str) -> bool:
        model: Any = WorkoutAssignment if kind == "workout" else NutritionAssignment
        n = await s.scalar(
            select(func.count()).where(
                model.gym_id == ctx.tenant_id,
                model.member_id == member.id,
                model.ended_at.is_(None),
            )
        )
        return bool(n)

    async def status(self, ctx: RequestContext) -> OnboardingStatusOut:
        available, review, offered = await self._offer(ctx)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            latest = await self._latest(s, ctx, member)
            plans: dict[str, OnboardingPlanOut] = {}
            kinds: list[Kind] = []
            for kind in ("workout", "nutrition"):
                has_plan = await self._has_plan(s, ctx, member, kind)
                req = latest.get(kind)
                if kind in offered and available and not has_plan and req is None:
                    kinds.append(kind)
                plans[kind] = await self._plan_out(s, kind, req, offered, available)
            prefill = await self._prefill(s, ctx, member)
            diet = await self._diet_change(s, ctx, member, offered, available)
        needs = available and bool(kinds) and not latest
        return OnboardingStatusOut(
            available=available,
            needs_onboarding=needs,
            review_required=review,
            kinds=kinds,
            workout=plans["workout"],
            nutrition=plans["nutrition"],
            prefill=prefill,
            diet=diet,
        )

    @staticmethod
    async def _diet_change(
        s: AsyncSession,
        ctx: RequestContext,
        member: Member,
        offered: set[str],
        available: bool,
    ) -> DietChangeOut:
        """Whether the member may rebuild their own meal plan now, and their current answers."""
        p: MemberFitnessProfile | None = await s.scalar(
            select(MemberFitnessProfile).where(
                MemberFitnessProfile.gym_id == ctx.tenant_id,
                MemberFitnessProfile.member_id == member.id,
            )
        )
        own = list(
            await s.scalars(
                select(AiGenerationRequest)
                .where(
                    AiGenerationRequest.gym_id == ctx.tenant_id,
                    AiGenerationRequest.member_id == member.id,
                    AiGenerationRequest.requested_by_gym_user == ctx.gym_user_id,
                    AiGenerationRequest.kind == "nutrition",
                )
                .order_by(AiGenerationRequest.created_at.desc())
                .limit(20)
            )
        )
        last = own[0].params if own else {}
        current = DietPrefs(
            dietary_preference=p.dietary_preference if p else None,
            food_restrictions=list(p.food_restrictions) if p else [],
            allergies=list(p.allergies) if p else [],
            meals_per_day=int(last.get("meals_per_day") or 4),
            cuisine=last.get("cuisine"),
        )

        def blocked(by: str, reason: str, next_on: date | None = None) -> DietChangeOut:
            return DietChangeOut(
                allowed=False,
                blocked_by=by,
                reason=reason,
                next_on=next_on,
                current=current,
            )

        if not available or "nutrition" not in offered:
            return blocked("unavailable", "Personal meal plans aren't available at your gym.")
        if p is None or p.height_cm is None:
            return blocked("setup", "Answer the setup questions on Home first.")
        active = (
            await s.execute(
                select(NutritionPlan.origin, NutritionPlan.created_by)
                .join(NutritionAssignment, NutritionAssignment.plan_id == NutritionPlan.id)
                .where(
                    NutritionAssignment.gym_id == ctx.tenant_id,
                    NutritionAssignment.member_id == member.id,
                    NutritionAssignment.ended_at.is_(None),
                )
            )
        ).all()
        if any(origin != "ai_assisted" or by != ctx.user_id for origin, by in active):
            return blocked(
                "trainer", "Your meal plan comes from your trainer. Ask them to change it."
            )
        if any(r.status in OPEN for r in own):
            return blocked("busy", "Your new meal plan is being prepared.")
        since = utcnow() - DIET_WINDOW
        recent = [r for r in own if r.status == "succeeded" and r.created_at > since]
        if len(recent) >= DIET_CHANGES_PER_WEEK:
            next_on = (recent[DIET_CHANGES_PER_WEEK - 1].created_at + DIET_WINDOW).date()
            return blocked(
                "limit",
                f"You can change your diet again on {next_on:%d %b}.",
                next_on,
            )
        return DietChangeOut(allowed=True, current=current)

    @staticmethod
    async def _plan_out(
        s: AsyncSession,
        kind: str,
        req: AiGenerationRequest | None,
        offered: set[str],
        available: bool,
    ) -> OnboardingPlanOut:
        if req is None:
            return OnboardingPlanOut(
                status="none" if available and kind in offered else "unavailable"
            )
        name = None
        if req.created_plan_id is not None:
            model: Any = WorkoutPlan if kind == "workout" else NutritionPlan
            name = await s.scalar(select(model.name).where(model.id == req.created_plan_id))
        return OnboardingPlanOut(
            status=req.status,
            delivered=bool((req.output or {}).get("delivered")),
            plan_name=name,
            error=req.error if req.status == "failed" else None,
        )

    @staticmethod
    async def _prefill(s: AsyncSession, ctx: RequestContext, member: Member) -> OnboardingPrefill:
        p: MemberFitnessProfile | None = await s.scalar(
            select(MemberFitnessProfile).where(
                MemberFitnessProfile.gym_id == ctx.tenant_id,
                MemberFitnessProfile.member_id == member.id,
            )
        )
        weight = await s.scalar(
            select(BodyMetric.weight_kg)
            .where(
                BodyMetric.gym_id == ctx.tenant_id,
                BodyMetric.member_id == member.id,
                BodyMetric.weight_kg.is_not(None),
            )
            .order_by(BodyMetric.measured_on.desc(), BodyMetric.created_at.desc())
            .limit(1)
        )
        return OnboardingPrefill(
            date_of_birth=member.date_of_birth,
            sex=member.sex,
            height_cm=p.height_cm if p else None,
            weight_kg=weight,
            activity_level=p.activity_level if p else None,
            dietary_preference=p.dietary_preference if p else None,
            food_restrictions=list(p.food_restrictions) if p else [],
            allergies=list(p.allergies) if p else [],
        )

    # --- submitting --------------------------------------------------------------------

    async def start(self, ctx: RequestContext, body: MemberOnboardingIn) -> OnboardingStatusOut:
        available, _, offered = await self._offer(ctx)
        if not available:
            raise ConflictError(
                "Personal plans aren't available at your gym yet", code="AI_UNAVAILABLE"
            )
        profile_goal, workout_goal = GOALS[body.goal]

        # 1. Personal details the gym may not have recorded (never overwrite staff data).
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            if member.date_of_birth is None:
                if body.date_of_birth is None:
                    raise ValidationFailedError("Enter your date of birth", field="date_of_birth")
                member.date_of_birth = body.date_of_birth
            if member.sex is None:
                if body.sex is None:
                    raise ValidationFailedError("Choose your sex", field="sex")
                member.sex = body.sex
            member_id = member.id
            latest = await self._latest(s, ctx, member)
            wanted = [
                k
                for k in ("workout", "nutrition")
                if k in offered
                and not await self._has_plan(s, ctx, member, k)
                and (latest.get(k) is None or latest[k].status == "failed")
            ]
        if not wanted:
            raise ConflictError("Your plans are already set up", code="ALREADY_ONBOARDED")

        # 2. Fitness profile and today's measurements (used for targets and future check-ins).
        progress = ProgressService(self.res)
        await progress.save_profile(
            ctx,
            None,
            FitnessProfileIn(
                height_cm=body.height_cm,
                activity_level=body.activity_level,
                goal=profile_goal,
                dietary_preference=body.dietary_preference,
                food_restrictions=body.food_restrictions,
                allergies=body.allergies,
                medical_flags=body.medical_flags,
                health_data_consent=body.health_data_consent,
            ),
        )
        await progress.add_metric(ctx, None, BodyMetricIn(weight_kg=body.weight_kg))

        # 3. Queue the plans. A plan that can't be built safely is skipped with the reason,
        # so the member still gets the other one.
        requests: dict[str, Any] = {
            "workout": WorkoutDraftRequest(
                member_id=member_id,
                name=f"My {workout_goal.replace('_', ' ')} plan",
                goal=workout_goal,
                level=body.level,
                days_per_week=body.days_per_week,
                session_minutes=body.session_minutes,
                equipment=EQUIPMENT[body.training_place],
                focus=body.notes,
            ),
            "nutrition": NutritionDraftRequest(
                member_id=member_id,
                name="My meal plan",
                meals_per_day=body.meals_per_day,
                alternatives_per_meal=1,
                cuisine=body.cuisine,
                notes=body.notes,
            ),
        }
        skipped: dict[str, str] = {}
        for kind in wanted:
            try:
                await self._queue(ctx, kind, requests[kind])
            except AppError as exc:  # unsafe targets, too few foods, monthly limit...
                skipped[kind] = _member_message(kind, exc.detail)
        if len(skipped) == len(wanted):
            raise ValidationFailedError(" ".join(skipped.values()), field="goal")
        out = await self.status(ctx)
        out.skipped = skipped
        return out

    async def change_diet(self, ctx: RequestContext, body: DietChangeIn) -> OnboardingStatusOut:
        """Save new food preferences and rebuild the member's own meal plan from them. The new
        plan replaces the current one when it's ready (or waits for review, per the gym)."""
        available, _, offered = await self._offer(ctx)
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            check = await self._diet_change(s, ctx, member, offered, available)
            if not check.allowed:
                raise ConflictError(
                    check.reason or "You can't change your diet right now",
                    code=f"DIET_CHANGE_{(check.blocked_by or 'blocked').upper()}",
                )
            p = (
                await s.scalars(
                    select(MemberFitnessProfile).where(
                        MemberFitnessProfile.gym_id == ctx.tenant_id,
                        MemberFitnessProfile.member_id == member.id,
                    )
                )
            ).one()  # _diet_change already required it
            # Keep everything but the food answers as it is.
            profile = FitnessProfileIn(
                height_cm=p.height_cm,
                activity_level=p.activity_level,
                goal=p.goal,
                dietary_preference=body.dietary_preference,
                food_restrictions=body.food_restrictions,
                allergies=body.allergies,
                medical_flags=list(p.medical_flags),
                health_data_consent=p.health_data_consent_at is not None,
            )
            member_id = member.id
        await ProgressService(self.res).save_profile(ctx, None, profile)
        try:
            await self._queue(
                ctx,
                "nutrition",
                NutritionDraftRequest(
                    member_id=member_id,
                    name="My meal plan",
                    meals_per_day=body.meals_per_day,
                    alternatives_per_meal=1,
                    cuisine=body.cuisine,
                    notes=body.notes,
                ),
            )
        except AppError as exc:
            raise ValidationFailedError(
                _member_message("nutrition", exc.detail), field="dietary_preference"
            ) from exc
        return await self.status(ctx)

    async def retry(self, ctx: RequestContext) -> OnboardingStatusOut:
        """Queue again any plan whose last attempt failed, with the same answers."""
        available, _, _ = await self._offer(ctx)
        if not available:
            raise ConflictError(
                "Personal plans aren't available at your gym yet", code="AI_UNAVAILABLE"
            )
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            failed = {
                k: dict(r.params)
                for k, r in (await self._latest(s, ctx, member)).items()
                if r.status == "failed" and not await self._has_plan(s, ctx, member, k)
            }
        if not failed:
            raise ConflictError("Nothing to retry", code="NOTHING_TO_RETRY")
        skipped: dict[str, str] = {}
        for kind, params in failed.items():
            model: Any = WorkoutDraftRequest if kind == "workout" else NutritionDraftRequest
            try:
                await self._queue(ctx, kind, model.model_validate(params))
            except AppError as exc:  # unsafe targets, too few foods, monthly limit...
                skipped[kind] = _member_message(kind, exc.detail)
        out = await self.status(ctx)
        out.skipped = skipped
        return out

    async def _queue(self, ctx: RequestContext, kind: str, body: Any) -> uuid.UUID:
        async def precheck(s: AsyncSession) -> None:
            if kind == "workout":
                await exercise_catalog(s, ctx.tenant_id, body.equipment, body.level)
                return
            gym = await s.get_one(Gym, ctx.tenant_id)
            member = await own_member(s, ctx)
            mc = await member_context(s, ctx.tenant_id, member, local_today(gym.timezone))
            await nutrition_targets(s, ctx.tenant_id, member.id, mc)
            await food_catalog(s, ctx.tenant_id, mc.diet, mc.exclusions)

        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await own_member(s, ctx)
            busy = await s.scalar(
                select(func.count()).where(
                    AiGenerationRequest.gym_id == ctx.tenant_id,
                    AiGenerationRequest.member_id == member.id,
                    AiGenerationRequest.requested_by_gym_user == ctx.gym_user_id,
                    AiGenerationRequest.kind == kind,
                    AiGenerationRequest.status.in_(OPEN),
                )
            )
        if busy:
            raise ConflictError(
                f"Your {KIND_LABEL[kind]} is already being prepared", code="AI_BUSY"
            )
        feature = F.WORKOUTS if kind == "workout" else F.NUTRITION
        return await self.ai._create(
            ctx, kind, body.member_id, body, feature, precheck, self_service=True
        )


def _member_message(kind: str, detail: str) -> str:
    """Staff-worded pipeline errors, rephrased for the member."""
    text = detail.replace("Set the member's targets manually before requesting an AI draft.", "")
    text = text.replace("the member's", "your").replace("this member's", "your")
    return (
        f"We couldn't build your {KIND_LABEL[kind]} automatically: {text.strip()} "
        "Your trainer can set one up for you."
    )
