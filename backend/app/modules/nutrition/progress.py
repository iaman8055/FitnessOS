"""Fitness profile, body metrics, BMI and nutrition targets for one member.

Health data (measurements, medical flags) is visible only to the member, their assigned
trainers and permitted staff (SECURITY.md §9). Storing medical flags requires the member's
consent (recorded with a timestamp).
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.dates import local_today
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.resources import Resources
from app.modules.audit import service as audit
from app.modules.members.models import Member
from app.modules.nutrition import calc
from app.modules.nutrition.access import own_member, visible_member
from app.modules.nutrition.models import BodyMetric, MemberFitnessProfile, NutritionTarget
from app.modules.nutrition.schemas import BodyMetricIn, FitnessProfileIn, TargetsCalcIn, TargetsIn
from app.modules.tenants.models import Gym
from app.modules.tenants.settings import load_settings
from app.security.context import RequestContext


class ProgressService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    async def _member(
        self, s: AsyncSession, ctx: RequestContext, member_id: uuid.UUID | None
    ) -> Member:
        return (
            await own_member(s, ctx)
            if member_id is None
            else await visible_member(s, ctx, member_id)
        )

    @staticmethod
    async def _profile(s: AsyncSession, member: Member) -> MemberFitnessProfile | None:
        result: MemberFitnessProfile | None = await s.scalar(
            select(MemberFitnessProfile).where(
                MemberFitnessProfile.gym_id == member.gym_id,
                MemberFitnessProfile.member_id == member.id,
            )
        )
        return result

    @staticmethod
    def profile_dict(
        member: Member, p: MemberFitnessProfile | None, today: date
    ) -> dict[str, Any] | None:
        age = calc.age_on(member.date_of_birth, today) if member.date_of_birth else None
        if p is None:
            return None
        return {
            "height_cm": p.height_cm,
            "activity_level": p.activity_level,
            "goal": p.goal,
            "dietary_preference": p.dietary_preference,
            "food_restrictions": list(p.food_restrictions),
            "allergies": list(p.allergies),
            "medical_flags": list(p.medical_flags),
            "health_data_consent_at": p.health_data_consent_at,
            "age": age,
            "sex": member.sex,
        }

    # --- profile -----------------------------------------------------------------------

    async def save_profile(
        self, ctx: RequestContext, member_id: uuid.UUID | None, body: FitnessProfileIn
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await self._member(s, ctx, member_id)
            p = await self._profile(s, member)
            if p is None:
                p = MemberFitnessProfile(gym_id=ctx.tenant_id, member_id=member.id)
                s.add(p)
            consent_now = body.health_data_consent or p.health_data_consent_at is not None
            if body.medical_flags and not consent_now:
                raise ValidationFailedError(
                    "Health information can only be stored with the member's consent",
                    field="health_data_consent",
                )
            if body.health_data_consent and p.health_data_consent_at is None:
                p.health_data_consent_at = utcnow()
            p.height_cm, p.activity_level, p.goal = body.height_cm, body.activity_level, body.goal
            p.dietary_preference = body.dietary_preference
            p.food_restrictions, p.allergies = body.food_restrictions, body.allergies
            p.medical_flags = list(body.medical_flags)
            p.updated_by = ctx.user_id
            await audit.record(
                s,
                "member.fitness_profile_updated",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=member.id,
                changes={
                    "goal": body.goal,
                    "activity": body.activity_level,
                    "medical_flags": len(body.medical_flags),
                },
                ip=ctx.ip,
            )

    # --- metrics -----------------------------------------------------------------------

    async def add_metric(
        self, ctx: RequestContext, member_id: uuid.UUID | None, body: BodyMetricIn
    ) -> BodyMetric:
        values = body.model_dump(exclude={"measured_on", "notes"})
        if all(v is None for v in values.values()):
            raise ValidationFailedError("Enter at least one measurement", field="weight_kg")
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            today = local_today(gym.timezone)
            member = await self._member(s, ctx, member_id)
            day = body.measured_on or today
            if day > today or day < today.replace(year=today.year - 5):
                raise ValidationFailedError(
                    "Choose a date within the last five years", field="measured_on"
                )
            m = BodyMetric(
                gym_id=ctx.tenant_id,
                member_id=member.id,
                measured_on=day,
                notes=body.notes,
                source="member" if member_id is None else "staff",
                recorded_by=ctx.user_id,
                **values,
            )
            s.add(m)
            await s.flush()
            await s.refresh(m)
            return m

    async def delete_metric(
        self, ctx: RequestContext, member_id: uuid.UUID | None, metric_id: uuid.UUID
    ) -> None:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await self._member(s, ctx, member_id)
            m = await s.scalar(
                select(BodyMetric).where(
                    BodyMetric.id == metric_id,
                    BodyMetric.gym_id == ctx.tenant_id,
                    BodyMetric.member_id == member.id,
                )
            )
            if m is None:
                raise NotFoundError("Measurement not found")
            await s.delete(m)

    # --- overview ----------------------------------------------------------------------

    async def overview(self, ctx: RequestContext, member_id: uuid.UUID | None) -> dict[str, Any]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            today = local_today(gym.timezone)
            member = await self._member(s, ctx, member_id)
            p = await self._profile(s, member)
            metrics = list(
                await s.scalars(
                    select(BodyMetric)
                    .where(BodyMetric.gym_id == ctx.tenant_id, BodyMetric.member_id == member.id)
                    .order_by(BodyMetric.measured_on.desc(), BodyMetric.created_at.desc())
                    .limit(200)
                )
            )
            target = await s.scalar(
                select(NutritionTarget).where(
                    NutritionTarget.gym_id == ctx.tenant_id, NutritionTarget.member_id == member.id
                )
            )
            latest_weight = next((m.weight_kg for m in metrics if m.weight_kg is not None), None)
            bmi = None
            if latest_weight is not None and p is not None and p.height_cm is not None:
                r = calc.bmi(
                    float(latest_weight),
                    float(p.height_cm),
                    asian_cutoffs=load_settings(gym.settings).bmi_asian_cutoffs,
                )
                bmi = {
                    "value": r.value,
                    "category": r.category,
                    "asian_category": r.asian_category,
                    "weight_kg": float(latest_weight),
                    "height_cm": float(p.height_cm),
                }
            return {
                "profile": self.profile_dict(member, p, today),
                "metrics": metrics,
                "bmi": bmi,
                "targets": target,
            }

    # --- targets -----------------------------------------------------------------------

    async def calculate(
        self, ctx: RequestContext, member_id: uuid.UUID | None, opts: TargetsCalcIn
    ) -> tuple[calc.TargetResult | None, list[str]]:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            gym = await s.get_one(Gym, ctx.tenant_id)
            today = local_today(gym.timezone)
            member = await self._member(s, ctx, member_id)
            p = await self._profile(s, member)
            latest = await s.scalar(
                select(BodyMetric)
                .where(
                    BodyMetric.gym_id == ctx.tenant_id,
                    BodyMetric.member_id == member.id,
                    BodyMetric.weight_kg.is_not(None),
                )
                .order_by(BodyMetric.measured_on.desc(), BodyMetric.created_at.desc())
                .limit(1)
            )
            missing = []
            if member.date_of_birth is None:
                missing.append("date of birth")
            if p is None or p.height_cm is None:
                missing.append("height")
            if latest is None:
                missing.append("a weight measurement")
            if missing:
                return None, missing
            assert (
                p is not None
                and p.height_cm is not None
                and latest is not None
                and latest.weight_kg is not None
            )
            assert member.date_of_birth is not None
            fat = await s.scalar(
                select(BodyMetric.body_fat_pct)
                .where(
                    BodyMetric.gym_id == ctx.tenant_id,
                    BodyMetric.member_id == member.id,
                    BodyMetric.body_fat_pct.is_not(None),
                )
                .order_by(BodyMetric.measured_on.desc())
                .limit(1)
            )
            result = calc.targets(
                calc.TargetInputs(
                    weight_kg=float(latest.weight_kg),
                    height_cm=float(p.height_cm),
                    age=calc.age_on(member.date_of_birth, today),
                    sex=(member.sex or "other"),  # type: ignore[arg-type]
                    activity=p.activity_level,  # type: ignore[arg-type]
                    goal=p.goal,  # type: ignore[arg-type]
                    body_fat_pct=float(fat) if (fat is not None and opts.use_body_fat) else None,
                    deficit_pct=opts.deficit_pct,
                    surplus_pct=opts.surplus_pct,
                    protein_g_per_kg=opts.protein_g_per_kg,
                    medical_flags=list(p.medical_flags),
                )
            )
            return result, []

    async def save_targets(
        self, ctx: RequestContext, member_id: uuid.UUID, body: TargetsIn
    ) -> NutritionTarget:
        snapshot: dict[str, Any] | None = None
        if body.from_calculation is not None:
            result, missing = await self.calculate(ctx, member_id, body.from_calculation)
            if result is None:
                raise ValidationFailedError(
                    f"Add {', '.join(missing)} first", field="from_calculation"
                )
            if result.blocked:
                raise ValidationFailedError(
                    " ".join(result.blocked_reasons) + " Set targets manually.",
                    field="from_calculation",
                )
            assert (
                result.kcal is not None
                and result.protein_g is not None
                and result.carbs_g is not None
                and result.fat_g is not None
            )
            values = {
                "kcal": result.kcal,
                "protein_g": result.protein_g,
                "carbs_g": result.carbs_g,
                "fat_g": result.fat_g,
                "fiber_g": result.fiber_g,
            }
            source, snapshot = "calculated", result.to_dict()
        else:
            if None in (body.kcal, body.protein_g, body.carbs_g, body.fat_g):
                raise ValidationFailedError("Enter calories, protein, carbs and fat", field="kcal")
            assert (
                body.kcal is not None
                and body.protein_g is not None
                and body.carbs_g is not None
                and body.fat_g is not None
            )
            implied = body.protein_g * 4 + body.carbs_g * 4 + body.fat_g * 9
            if abs(implied - body.kcal) > body.kcal * 0.15:
                raise ValidationFailedError(
                    f"Macros add up to {implied} kcal; that's more than 15% away from {body.kcal}",
                    field="kcal",
                )
            values = {
                "kcal": body.kcal,
                "protein_g": body.protein_g,
                "carbs_g": body.carbs_g,
                "fat_g": body.fat_g,
                "fiber_g": body.fiber_g,
            }
            source = "manual"
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            member = await visible_member(s, ctx, member_id)
            t = await s.scalar(
                select(NutritionTarget)
                .where(
                    NutritionTarget.gym_id == ctx.tenant_id, NutritionTarget.member_id == member.id
                )
                .with_for_update()
            )
            if t is None:
                t = NutritionTarget(
                    gym_id=ctx.tenant_id, member_id=member.id, source=source, **values
                )
                s.add(t)
            for k, v in values.items():
                setattr(t, k, v)
            t.source, t.calc_snapshot, t.note, t.set_by = source, snapshot, body.note, ctx.user_id
            t.updated_at = utcnow()
            await audit.record(
                s,
                "member.nutrition_targets_set",
                gym_id=ctx.tenant_id,
                actor_user_id=ctx.user_id,
                entity_type="member",
                entity_id=member.id,
                changes={"source": source, **values},
                ip=ctx.ip,
            )
            await s.flush()
            await s.refresh(t)
            return t
