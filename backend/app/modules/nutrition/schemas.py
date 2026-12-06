import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas import StrictModel

Activity = Literal["sedentary", "light", "moderate", "active", "very_active"]
Goal = Literal["fat_loss", "maintenance", "muscle_gain"]
Diet = Literal["veg", "vegan", "eggetarian", "non_veg", "jain"]
MedicalFlag = Literal[
    "pregnancy",
    "lactation",
    "diabetes",
    "hypertension",
    "heart_condition",
    "kidney_disease",
    "thyroid",
    "pcos",
    "eating_disorder",
    "injury",
    "other",
]


def _tags(v: list[str]) -> list[str]:
    return sorted({t.strip().lower()[:40] for t in v if t.strip()})


# --- fitness profile -----------------------------------------------------------------------


class FitnessProfileIn(StrictModel):
    height_cm: Decimal | None = Field(default=None, ge=100, le=250, decimal_places=1)
    activity_level: Activity = "light"
    goal: Goal = "maintenance"
    dietary_preference: Diet | None = None
    food_restrictions: list[str] = Field(default_factory=list, max_length=20)
    allergies: list[str] = Field(default_factory=list, max_length=20)
    medical_flags: list[MedicalFlag] = Field(default_factory=list, max_length=11)
    health_data_consent: bool = Field(
        default=False, description="Member agrees to store health-related data for coaching"
    )

    @field_validator("food_restrictions", "allergies")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _tags(v)


class FitnessProfileOut(BaseModel):
    height_cm: Decimal | None
    activity_level: Activity
    goal: Goal
    dietary_preference: Diet | None
    food_restrictions: list[str]
    allergies: list[str]
    medical_flags: list[str]
    health_data_consent_at: datetime | None
    age: int | None
    sex: str | None


# --- body metrics --------------------------------------------------------------------------


class BodyMetricIn(StrictModel):
    measured_on: date | None = None
    weight_kg: Decimal | None = Field(default=None, ge=20, le=350, decimal_places=1)
    body_fat_pct: Decimal | None = Field(default=None, ge=2, le=70, decimal_places=1)
    waist_cm: Decimal | None = Field(default=None, ge=30, le=250, decimal_places=1)
    hip_cm: Decimal | None = Field(default=None, ge=30, le=250, decimal_places=1)
    chest_cm: Decimal | None = Field(default=None, ge=30, le=250, decimal_places=1)
    arm_cm: Decimal | None = Field(default=None, ge=10, le=100, decimal_places=1)
    thigh_cm: Decimal | None = Field(default=None, ge=20, le=150, decimal_places=1)
    notes: str | None = Field(default=None, max_length=300)


class BodyMetricOut(BaseModel):
    id: uuid.UUID
    measured_on: date
    weight_kg: Decimal | None
    body_fat_pct: Decimal | None
    waist_cm: Decimal | None
    hip_cm: Decimal | None
    chest_cm: Decimal | None
    arm_cm: Decimal | None
    thigh_cm: Decimal | None
    notes: str | None
    source: Literal["member", "staff"]
    created_at: datetime


class BmiOut(BaseModel):
    value: float
    category: str
    asian_category: str | None
    weight_kg: float
    height_cm: float
    label: Literal["estimate"] = "estimate"


class TargetsCalcIn(StrictModel):
    deficit_pct: float = Field(default=15, ge=0, le=25)
    surplus_pct: float = Field(default=10, ge=0, le=15)
    protein_g_per_kg: float = Field(default=1.6, ge=1.0, le=2.5)
    use_body_fat: bool = True


class CalcResultOut(BaseModel):
    blocked: bool
    blocked_reasons: list[str]
    method: str | None
    bmr: float | None
    tdee: float | None
    kcal: int | None
    protein_g: int | None
    carbs_g: int | None
    fat_g: int | None
    fiber_g: int | None
    floor_applied: bool
    notes: list[str]
    version: str
    missing: list[str] = Field(default_factory=list, description="Data needed before calculating")


class TargetsIn(StrictModel):
    """Save the calculated values (``from_calculation``) or set targets manually."""

    from_calculation: TargetsCalcIn | None = None
    kcal: int | None = Field(default=None, ge=800, le=6000)
    protein_g: int | None = Field(default=None, ge=0, le=500)
    carbs_g: int | None = Field(default=None, ge=0, le=1000)
    fat_g: int | None = Field(default=None, ge=0, le=400)
    fiber_g: int | None = Field(default=None, ge=0, le=100)
    note: str | None = Field(default=None, max_length=300)


class TargetsOut(BaseModel):
    source: Literal["calculated", "manual"]
    kcal: int
    protein_g: int
    carbs_g: int
    fat_g: int
    fiber_g: int | None
    note: str | None
    calc_snapshot: dict[str, object] | None
    updated_at: datetime


class ProgressOut(BaseModel):
    profile: FitnessProfileOut | None
    metrics: list[BodyMetricOut]
    bmi: BmiOut | None
    targets: TargetsOut | None


# --- foods ---------------------------------------------------------------------------------


class FoodOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    diet_tags: list[str]
    serving_name: str
    serving_grams: Decimal
    kcal: Decimal
    protein_g: Decimal
    carbs_g: Decimal
    fat_g: Decimal
    fiber_g: Decimal
    source: Literal["global", "custom"]
    status: Literal["active", "archived"]


class FoodIn(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=24)
    diet_tags: list[Literal["veg", "vegan", "egg", "non_veg", "jain"]] = Field(
        default_factory=list, max_length=5
    )
    serving_name: str = Field(min_length=1, max_length=60)
    serving_grams: Decimal = Field(gt=0, le=2000, decimal_places=1)
    kcal: Decimal = Field(ge=0, le=900, decimal_places=1)
    protein_g: Decimal = Field(ge=0, le=100, decimal_places=1)
    carbs_g: Decimal = Field(ge=0, le=100, decimal_places=1)
    fat_g: Decimal = Field(ge=0, le=100, decimal_places=1)
    fiber_g: Decimal = Field(default=Decimal(0), ge=0, le=100, decimal_places=1)


class FoodUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, min_length=2, max_length=24)
    diet_tags: list[Literal["veg", "vegan", "egg", "non_veg", "jain"]] | None = None
    serving_name: str | None = Field(default=None, min_length=1, max_length=60)
    serving_grams: Decimal | None = Field(default=None, gt=0, le=2000, decimal_places=1)
    kcal: Decimal | None = Field(default=None, ge=0, le=900, decimal_places=1)
    protein_g: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=1)
    carbs_g: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=1)
    fat_g: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=1)
    fiber_g: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=1)
    status: Literal["active", "archived"] | None = None


# --- plans ---------------------------------------------------------------------------------


class Macros(BaseModel):
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fiber_g: float


class OptionItemIn(StrictModel):
    food_id: uuid.UUID
    grams: Decimal = Field(gt=0, le=2000, decimal_places=1)


class OptionIn(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    items: list[OptionItemIn] = Field(min_length=1, max_length=15)


class MealIn(StrictModel):
    name: str = Field(min_length=1, max_length=60)
    time_of_day: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    notes: str | None = Field(default=None, max_length=300)
    options: list[OptionIn] = Field(
        min_length=1,
        max_length=5,
        description="The first option is the plan; the rest are approved alternatives",
    )


class NutritionDocIn(StrictModel):
    kcal_target: int | None = Field(default=None, ge=800, le=6000)
    protein_target_g: int | None = Field(default=None, ge=0, le=500)
    notes: str | None = Field(default=None, max_length=2000)
    meals: list[MealIn] = Field(max_length=10)


class OptionItemOut(BaseModel):
    food_id: uuid.UUID
    food_name: str
    grams: Decimal
    macros: Macros


class OptionOut(BaseModel):
    id: uuid.UUID
    position: int
    label: str
    items: list[OptionItemOut]
    macros: Macros


class MealOut(BaseModel):
    id: uuid.UUID
    position: int
    name: str
    time_of_day: str | None
    notes: str | None
    options: list[OptionOut]


class NutritionVersionOut(BaseModel):
    id: uuid.UUID
    version_no: int
    status: Literal["draft", "published"]
    kcal_target: int | None
    protein_target_g: int | None
    notes: str | None
    change_note: str | None
    published_at: datetime | None
    meals: list[MealOut]
    day_macros: Macros = Field(description="Planned option of every meal")


class NutritionPlanOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    diet: Diet | None
    kind: Literal["template", "member"]
    member_id: uuid.UUID | None
    member_name: str | None
    status: Literal["draft", "published", "archived"]
    origin: Literal["manual", "ai_assisted"]
    current_version_id: uuid.UUID | None
    has_draft: bool
    active_assignments: int
    updated_at: datetime


class NutritionVersionBrief(BaseModel):
    id: uuid.UUID
    version_no: int
    status: Literal["draft", "published"]
    change_note: str | None
    published_at: datetime | None
    active_assignments: int


class NutritionPlanDetailOut(NutritionPlanOut):
    versions: list[NutritionVersionBrief]
    editable: NutritionVersionOut | None


class NutritionPlanCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    diet: Diet | None = None
    kind: Literal["template", "member"] = "template"
    member_id: uuid.UUID | None = None


class NutritionPlanUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    diet: Diet | None = None


class NutritionPublishBody(StrictModel):
    change_note: str | None = Field(default=None, max_length=300)
    move_active_assignments: bool = False
    ai_reviewed: bool = Field(
        default=False,
        description="Required for AI-assisted plans: the publisher has reviewed the content",
    )


class NutritionDuplicateBody(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal["template", "member"] = "template"
    member_id: uuid.UUID | None = None


class NutritionAssignBody(StrictModel):
    plan_id: uuid.UUID
    member_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class NutritionAssignmentOut(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    version_id: uuid.UUID
    version_no: int
    member_id: uuid.UUID
    member_name: str
    starts_on: date
    ended_at: datetime | None
    end_reason: str | None
    days_logged_last_14: int


# --- member daily log ----------------------------------------------------------------------


class CustomItemIn(StrictModel):
    food_id: uuid.UUID
    grams: Decimal = Field(gt=0, le=2000, decimal_places=1)


class MealLogIn(StrictModel):
    choice: Literal["planned", "alternative", "custom", "skipped"]
    option_id: uuid.UUID | None = Field(default=None, description="Required for 'alternative'")
    portion: Decimal = Field(default=Decimal("1"), ge=Decimal("0.25"), le=3, decimal_places=2)
    custom_items: list[CustomItemIn] = Field(default_factory=list, max_length=15)


class MealLogOut(BaseModel):
    meal_id: uuid.UUID
    choice: Literal["planned", "alternative", "custom", "skipped"]
    option_id: uuid.UUID | None
    portion: Decimal
    macros: Macros
    custom_items: list[OptionItemOut]


class NutritionDayOut(BaseModel):
    date: date
    plan_name: str | None
    plan_origin: Literal["manual", "ai_assisted"] | None
    version: NutritionVersionOut | None
    logged: list[MealLogOut]
    eaten: Macros
    planned: Macros | None
    targets: TargetsOut | None
