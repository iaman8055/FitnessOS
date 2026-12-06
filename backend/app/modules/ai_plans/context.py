"""What the model is told: an anonymised member profile and grounded catalogs.

Minimum necessary data (SECURITY.md, ARCHITECTURE §11): no name, phone, email, member code or
date of birth leaves the server, only an opaque reference and fitness-relevant fields. Trainer
free text is scrubbed of contact details and the member's name. Catalog entries get short refs
("E12", "F7") that are mapped back to database ids, so the model can only pick real items.
"""

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailedError
from app.modules.members.models import Member
from app.modules.nutrition import calc
from app.modules.nutrition.models import BodyMetric, Food, MemberFitnessProfile, NutritionTarget
from app.modules.workouts.models import Exercise

# Member dietary preference → food diet tags that are acceptable.
DIET_TAGS: dict[str, set[str]] = {
    "veg": {"veg"},
    "vegan": {"vegan"},
    "eggetarian": {"veg", "egg"},
    "jain": {"jain"},
}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s-]{6,}\d")


def member_ref(gym_id: uuid.UUID, member_id: uuid.UUID) -> str:
    return "M-" + hashlib.sha256(f"{gym_id}:{member_id}".encode()).hexdigest()[:10]


def redact(text: str | None, member: Member | None) -> str | None:
    if not text:
        return None
    out = _PHONE.sub("[number]", _EMAIL.sub("[email]", text))
    if member is not None:
        for name in (member.first_name, member.last_name):
            if name and len(name) >= 2:
                out = re.sub(rf"\b{re.escape(name)}\b", "the member", out, flags=re.IGNORECASE)
    return out.strip()


@dataclass(slots=True)
class MemberContext:
    profile: dict[str, Any]
    diet: str | None = None
    exclusions: list[str] = field(default_factory=list)
    weight_kg: float | None = None
    height_cm: float | None = None
    age: int | None = None
    sex: str | None = None
    activity: str | None = None
    goal: str | None = None
    body_fat_pct: float | None = None
    medical_flags: list[str] = field(default_factory=list)


async def member_context(
    s: AsyncSession, gym_id: uuid.UUID, member: Member, today: date
) -> MemberContext:
    p: MemberFitnessProfile | None = await s.scalar(
        select(MemberFitnessProfile).where(
            MemberFitnessProfile.gym_id == gym_id, MemberFitnessProfile.member_id == member.id
        )
    )
    metrics = list(
        await s.scalars(
            select(BodyMetric)
            .where(BodyMetric.gym_id == gym_id, BodyMetric.member_id == member.id)
            .order_by(BodyMetric.measured_on.desc(), BodyMetric.created_at.desc())
            .limit(30)
        )
    )
    weight = next((float(m.weight_kg) for m in metrics if m.weight_kg is not None), None)
    fat = next((float(m.body_fat_pct) for m in metrics if m.body_fat_pct is not None), None)
    height = float(p.height_cm) if p and p.height_cm is not None else None
    age = calc.age_on(member.date_of_birth, today) if member.date_of_birth else None
    # Health considerations only travel with recorded consent (they're stored only with it).
    flags = list(p.medical_flags) if p and p.health_data_consent_at else []
    exclusions = sorted({*(p.allergies if p else []), *(p.food_restrictions if p else [])})
    trend = None
    weighed = [m for m in metrics if m.weight_kg is not None]
    if len(weighed) >= 2:
        trend = round(float(weighed[0].weight_kg or 0) - float(weighed[-1].weight_kg or 0), 1)
    profile: dict[str, Any] = {
        "ref": member_ref(gym_id, member.id),
        "age": age,
        "under_18": age is not None and age < 18,
        "sex": member.sex,
        "height_cm": height,
        "weight_kg": weight,
        "bmi": calc.bmi(weight, height, asian_cutoffs=False).value if weight and height else None,
        "body_fat_pct": fat,
        "weight_change_kg_recent": trend,
        "goal": p.goal if p else None,
        "activity_level": p.activity_level if p else None,
        "dietary_preference": p.dietary_preference if p else None,
        "allergies_and_foods_to_avoid": exclusions,
        "health_considerations": flags,
    }
    return MemberContext(
        profile=profile,
        diet=p.dietary_preference if p else None,
        exclusions=exclusions,
        weight_kg=weight,
        height_cm=height,
        age=age,
        sex=member.sex,
        activity=p.activity_level if p else None,
        goal=p.goal if p else None,
        body_fat_pct=fat,
        medical_flags=list(p.medical_flags) if p else [],
    )


async def nutrition_targets(
    s: AsyncSession, gym_id: uuid.UUID, member_id: uuid.UUID, mc: MemberContext
) -> tuple[int, int]:
    """Saved targets win; otherwise the deterministic calculation. AI never invents targets."""
    saved: NutritionTarget | None = await s.scalar(
        select(NutritionTarget).where(
            NutritionTarget.gym_id == gym_id, NutritionTarget.member_id == member_id
        )
    )
    if saved is not None:
        kcal, protein = saved.kcal, saved.protein_g
    else:
        missing = [
            label
            for label, value in (
                ("date of birth", mc.age),
                ("height", mc.height_cm),
                ("a weight measurement", mc.weight_kg),
            )
            if value is None
        ]
        if missing:
            raise ValidationFailedError(
                f"Set the member's nutrition targets or add {', '.join(missing)} first",
                field="member_id",
            )
        assert mc.weight_kg is not None and mc.height_cm is not None and mc.age is not None
        result = calc.targets(
            calc.TargetInputs(
                weight_kg=mc.weight_kg,
                height_cm=mc.height_cm,
                age=mc.age,
                sex=(mc.sex or "other"),  # type: ignore[arg-type]
                activity=(mc.activity or "light"),  # type: ignore[arg-type]
                goal=(mc.goal or "maintenance"),  # type: ignore[arg-type]
                body_fat_pct=mc.body_fat_pct,
                medical_flags=mc.medical_flags,
            )
        )
        if result.blocked or result.kcal is None or result.protein_g is None:
            raise ValidationFailedError(
                " ".join(result.blocked_reasons)
                + " Set the member's targets manually before requesting an AI draft.",
                field="member_id",
            )
        kcal, protein = result.kcal, result.protein_g
    floor = 1500 if mc.sex == "male" else 1200
    if kcal < floor:
        raise ValidationFailedError(
            f"AI drafts need a calorie target of at least {floor} kcal. "
            "Build very low-calorie plans manually.",
            field="member_id",
        )
    return kcal, protein


# --- catalogs ------------------------------------------------------------------------------


@dataclass(slots=True)
class Catalog:
    entries: list[dict[str, Any]]  # sent to the model (and to the fake provider)
    by_ref: dict[str, Any]  # ref → ORM row


async def exercise_catalog(
    s: AsyncSession, gym_id: uuid.UUID, equipment: list[str], level: str
) -> Catalog:
    rows = list(
        await s.scalars(
            select(Exercise)
            .where(
                (Exercise.gym_id.is_(None)) | (Exercise.gym_id == gym_id),
                Exercise.status == "active",
            )
            .order_by(Exercise.category, Exercise.primary_muscle, Exercise.name)
        )
    )
    have = {e.strip().lower() for e in equipment} | {"bodyweight"}
    if equipment:
        rows = [r for r in rows if {e.lower() for e in r.equipment} <= have]
    if level == "beginner":
        rows = [r for r in rows if r.difficulty != "advanced"]
    if len(rows) < 6:
        raise ValidationFailedError(
            "Too few exercises match the equipment chosen. Add equipment or custom exercises.",
            field="equipment",
        )
    entries, by_ref = [], {}
    for i, r in enumerate(rows, start=1):
        ref = f"E{i}"
        by_ref[ref] = r
        entries.append(
            {
                "ref": ref,
                "name": r.name,
                "category": r.category,
                "primary_muscle": r.primary_muscle,
                "equipment": list(r.equipment),
                "difficulty": r.difficulty,
            }
        )
    return Catalog(entries, by_ref)


def _allowed_food(f: Food, diet: str | None, exclusions: list[str]) -> bool:
    tags = DIET_TAGS.get(diet or "")
    if tags is not None and not (tags & set(f.diet_tags)):
        return False
    hay = f"{f.name} {f.category}".lower()
    for term in exclusions:
        t = term.lower().strip()
        if t and (t in hay or (t.endswith("s") and t[:-1] in hay)):
            return False
    return True


async def food_catalog(
    s: AsyncSession, gym_id: uuid.UUID, diet: str | None, exclusions: list[str]
) -> Catalog:
    rows = [
        f
        for f in await s.scalars(
            select(Food)
            .where((Food.gym_id.is_(None)) | (Food.gym_id == gym_id), Food.status == "active")
            .order_by(Food.category, Food.name)
        )
        if _allowed_food(f, diet, exclusions)
    ]
    if len(rows) < 8:
        raise ValidationFailedError(
            "Too few foods fit this member's diet and restrictions. Add custom foods first.",
            field="member_id",
        )
    entries, by_ref = [], {}
    for i, f in enumerate(rows, start=1):
        ref = f"F{i}"
        by_ref[ref] = f
        entries.append(
            {
                "ref": ref,
                "name": f.name,
                "category": f.category,
                "serving": f"{f.serving_name} ({float(f.serving_grams):g} g)",
                "kcal": float(f.kcal),
                "protein_g": float(f.protein_g),
                "carbs_g": float(f.carbs_g),
                "fat_g": float(f.fat_g),
                "fiber_g": float(f.fiber_g),
            }
        )
    return Catalog(entries, by_ref)
