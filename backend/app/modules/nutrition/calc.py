"""Pure, deterministic fitness calculations (ADR-012). Every result is an *estimate* and carries
the method, inputs and calculation version so it can be reproduced later.

References:
- BMI = kg / m²; WHO adult categories; WHO expert consultation (2004) Asian cut-offs
  (≥23 increased risk, ≥27.5 high risk).
- BMR: Mifflin-St Jeor (1990): 10·kg + 6.25·cm - 5·age + 5 (men) / -161 (women).
  Katch-McArdle: 370 + 21.6·lean mass (kg), used when body-fat % is known.
- TDEE = BMR x activity factor (1.2 / 1.375 / 1.55 / 1.725 / 1.9).
"""

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

CALC_VERSION = "calc-2026.1"

Sex = Literal["female", "male", "other"]
Activity = Literal["sedentary", "light", "moderate", "active", "very_active"]
Goal = Literal["fat_loss", "maintenance", "muscle_gain"]

ACTIVITY_FACTORS: dict[str, float] = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}
# Medical flags that disable automated targets (a trainer/clinician must set them).
BLOCKING_FLAGS = frozenset(
    {"pregnancy", "lactation", "diabetes", "heart_condition", "kidney_disease", "eating_disorder"}
)


def _r(value: float, places: int = 1) -> float:
    q = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(q, rounding=ROUND_HALF_UP))


def age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


@dataclass(frozen=True)
class BmiResult:
    value: float
    category: str
    asian_category: str | None


def bmi(weight_kg: float, height_cm: float, *, asian_cutoffs: bool = False) -> BmiResult:
    if weight_kg <= 0 or height_cm <= 0:
        raise ValueError("weight and height must be positive")
    m = height_cm / 100
    value = weight_kg / (m * m)
    if value < 18.5:
        category = "underweight"
    elif value < 25:
        category = "normal"
    elif value < 30:
        category = "overweight"
    else:
        category = "obese"
    asian = None
    if asian_cutoffs:
        asian = (
            "underweight"
            if value < 18.5
            else "normal"
            if value < 23
            else "increased_risk"
            if value < 27.5
            else "high_risk"
        )
    return BmiResult(_r(value), category, asian)


def bmr_mifflin(weight_kg: float, height_cm: float, age: int, sex: Sex) -> float:
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    offset = {"male": 5.0, "female": -161.0, "other": -78.0}[sex]  # "other": midpoint, documented
    return base + offset


def bmr_katch(weight_kg: float, body_fat_pct: float) -> float:
    lean = weight_kg * (1 - body_fat_pct / 100)
    return 370 + 21.6 * lean


@dataclass
class TargetInputs:
    weight_kg: float
    height_cm: float
    age: int
    sex: Sex
    activity: Activity
    goal: Goal
    body_fat_pct: float | None = None
    deficit_pct: float = 15.0  # fat loss: 15-20 %
    surplus_pct: float = 10.0  # muscle gain: 5-10 %
    protein_g_per_kg: float = 1.6  # 1.2-2.2
    medical_flags: list[str] = field(default_factory=list)


@dataclass
class TargetResult:
    blocked: bool
    blocked_reasons: list[str]
    method: str | None = None
    bmr: float | None = None
    tdee: float | None = None
    kcal: int | None = None
    protein_g: int | None = None
    carbs_g: int | None = None
    fat_g: int | None = None
    fiber_g: int | None = None
    floor_applied: bool = False
    notes: list[str] = field(default_factory=list)
    version: str = CALC_VERSION
    inputs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def targets(inp: TargetInputs) -> TargetResult:
    """Daily calorie and macro estimates, or a block with reasons when automation is unsafe."""
    inputs = asdict(inp)
    reasons: list[str] = []
    if inp.age < 18:
        reasons.append("Under 18: targets must be set by a trainer or healthcare professional.")
    if inp.age > 65:
        reasons.append("Over 65: targets must be set by a trainer or healthcare professional.")
    flagged = sorted(BLOCKING_FLAGS & set(inp.medical_flags))
    if flagged:
        reasons.append(
            f"Medical considerations ({', '.join(flagged)}): ask a healthcare professional."
        )
    for name, value, lo, hi in (
        ("weight_kg", inp.weight_kg, 25, 300),
        ("height_cm", inp.height_cm, 120, 230),
        ("deficit_pct", inp.deficit_pct, 0, 25),
        ("surplus_pct", inp.surplus_pct, 0, 15),
        ("protein_g_per_kg", inp.protein_g_per_kg, 1.0, 2.5),
    ):
        if not lo <= value <= hi:
            reasons.append(f"{name} is outside the supported range ({lo}-{hi}).")
    if inp.body_fat_pct is not None and not 3 <= inp.body_fat_pct <= 60:
        reasons.append("Body fat % is outside the supported range (3-60).")
    if reasons:
        return TargetResult(blocked=True, blocked_reasons=reasons, inputs=inputs)

    notes: list[str] = []
    if inp.body_fat_pct is not None:
        method = "katch_mcardle"
        bmr_v = bmr_katch(inp.weight_kg, inp.body_fat_pct)
    else:
        method = "mifflin_st_jeor"
        bmr_v = bmr_mifflin(inp.weight_kg, inp.height_cm, inp.age, inp.sex)
        if inp.sex == "other":
            notes.append("Sex not specified: used the midpoint of the male and female equations.")
    tdee_v = bmr_v * ACTIVITY_FACTORS[inp.activity]
    if inp.goal == "fat_loss":
        kcal = tdee_v * (1 - inp.deficit_pct / 100)
    elif inp.goal == "muscle_gain":
        kcal = tdee_v * (1 + inp.surplus_pct / 100)
    else:
        kcal = tdee_v
    floor = max(bmr_v, 1500.0 if inp.sex == "male" else 1200.0)
    floor_applied = kcal < floor
    if floor_applied:
        kcal = floor
        notes.append("Raised to the safety floor (never below BMR or 1,200/1,500 kcal).")

    # Protein from body weight; for BMI ≥ 30 use the weight at BMI 25 to avoid inflated targets.
    protein_weight = inp.weight_kg
    if bmi(inp.weight_kg, inp.height_cm).value >= 30:
        protein_weight = 25 * (inp.height_cm / 100) ** 2
        notes.append("BMI ≥ 30: protein based on adjusted body weight (BMI 25).")
    protein = protein_weight * inp.protein_g_per_kg
    fat = kcal * 0.25 / 9
    carbs = max(0.0, (kcal - protein * 4 - fat * 9) / 4)
    fiber = kcal / 1000 * 14

    return TargetResult(
        blocked=False,
        blocked_reasons=[],
        method=method,
        bmr=_r(bmr_v, 0),
        tdee=_r(tdee_v, 0),
        kcal=round(kcal / 10) * 10,
        protein_g=round(protein),
        carbs_g=round(carbs),
        fat_g=round(fat),
        fiber_g=round(fiber),
        floor_applied=floor_applied,
        notes=notes,
        inputs=inputs,
    )


def macros_for(per100: dict[str, float], grams: float) -> dict[str, float]:
    """Scale per-100 g values to a quantity; rounded to 0.1."""
    f = grams / 100
    return {k: _r(v * f) for k, v in per100.items()}
