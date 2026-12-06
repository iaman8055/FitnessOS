import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas import StrictModel

Kind = Literal["workout", "nutrition", "alternatives"]
Status = Literal["queued", "running", "succeeded", "failed"]

# --- requests from the trainer --------------------------------------------------------------


class WorkoutDraftRequest(StrictModel):
    member_id: uuid.UUID
    name: str | None = Field(default=None, min_length=2, max_length=120)
    goal: Literal["strength", "hypertrophy", "fat_loss", "endurance", "general"] = "general"
    level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    days_per_week: int = Field(default=3, ge=1, le=7)
    session_minutes: int = Field(default=60, ge=20, le=150)
    equipment: list[str] = Field(
        default_factory=list,
        max_length=30,
        description="Equipment available. Empty means a fully equipped gym.",
    )
    focus: str | None = Field(
        default=None,
        max_length=500,
        description="Coaching notes for the draft. Don't include names or contact details.",
    )


class NutritionDraftRequest(StrictModel):
    member_id: uuid.UUID
    name: str | None = Field(default=None, min_length=2, max_length=120)
    meals_per_day: int = Field(default=4, ge=3, le=6)
    alternatives_per_meal: int = Field(default=1, ge=0, le=2)
    cuisine: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=500)


class AlternativeItemIn(StrictModel):
    food_id: uuid.UUID
    grams: Decimal = Field(gt=0, le=2000)


class MealAlternativesRequest(StrictModel):
    member_id: uuid.UUID | None = Field(
        default=None, description="Use the member's restrictions; omit for template plans"
    )
    diet: Literal["veg", "vegan", "eggetarian", "non_veg", "jain"] | None = None
    meal_name: str = Field(default="Meal", max_length=60)
    items: list[AlternativeItemIn] = Field(min_length=1, max_length=15)
    count: int = Field(default=2, ge=1, le=3)
    notes: str | None = Field(default=None, max_length=300)


# --- structured output requested from the model -------------------------------------------
# Kept flat and free of optional fields so the JSON schema works with constrained decoding.


class AiExercise(BaseModel):
    ref: str = Field(max_length=8)
    sets: int = Field(ge=1, le=10)
    reps: str = Field(min_length=1, max_length=20)
    rest_sec: int = Field(ge=0, le=300)
    load: str = Field(max_length=40)
    notes: str = Field(max_length=200)
    alternative_refs: list[str] = Field(max_length=3)


class AiDay(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    est_duration_min: int = Field(ge=10, le=180)
    exercises: list[AiExercise] = Field(min_length=1, max_length=12)


class AiWorkoutPlan(BaseModel):
    split_name: str = Field(max_length=80)
    notes: str = Field(max_length=600)
    days: list[AiDay] = Field(min_length=1, max_length=7)


class AiItem(BaseModel):
    ref: str = Field(max_length=8)
    grams: int = Field(ge=5, le=1000)


class AiOption(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    items: list[AiItem] = Field(min_length=1, max_length=8)


class AiMeal(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    time_of_day: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    options: list[AiOption] = Field(min_length=1, max_length=3)


class AiNutritionPlan(BaseModel):
    notes: str = Field(max_length=600)
    meals: list[AiMeal] = Field(min_length=3, max_length=6)


class AiAlternatives(BaseModel):
    alternatives: list[AiOption] = Field(min_length=1, max_length=3)


# --- responses -----------------------------------------------------------------------------


class SuggestedItem(BaseModel):
    food_id: uuid.UUID
    food_name: str
    grams: Decimal
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fiber_g: float


class SuggestedOption(BaseModel):
    label: str
    items: list[SuggestedItem]
    kcal: float
    protein_g: float


class AiRequestOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    status: Status
    member_id: uuid.UUID | None
    member_name: str | None
    params: dict[str, Any]
    provider: str
    model: str | None
    template: str | None
    attempts: int
    error: str | None
    validation_errors: list[str] | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int | None
    created_plan_id: uuid.UUID | None
    suggestions: list[SuggestedOption] | None = Field(
        default=None, description="Meal alternatives (kind=alternatives) to add to a draft"
    )
    created_at: datetime
    finished_at: datetime | None


class AiUsageOut(BaseModel):
    used_this_month: int
    limit: int | None
    available: bool = Field(description="Plan includes AI drafts and the server has a provider")
    provider: str
