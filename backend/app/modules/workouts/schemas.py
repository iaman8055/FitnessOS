import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas import StrictModel

Category = Literal["strength", "cardio", "mobility", "core", "plyometric"]
Difficulty = Literal["beginner", "intermediate", "advanced"]
Goal = Literal["strength", "hypertrophy", "fat_loss", "endurance", "general"]
PlanKind = Literal["template", "member"]
PlanStatus = Literal["draft", "published", "archived"]


# --- exercises -----------------------------------------------------------------------------


class ExerciseOut(BaseModel):
    id: uuid.UUID
    name: str
    category: Category
    primary_muscle: str
    secondary_muscles: list[str]
    equipment: list[str]
    difficulty: Difficulty
    is_unilateral: bool
    instructions: list[str]
    video_url: str | None
    source: Literal["global", "custom"]
    status: Literal["active", "archived"]


class ExerciseCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    category: Category
    primary_muscle: str = Field(min_length=2, max_length=40)
    secondary_muscles: list[str] = Field(default_factory=list, max_length=8)
    equipment: list[str] = Field(default_factory=list, max_length=8)
    difficulty: Difficulty = "beginner"
    is_unilateral: bool = False
    instructions: list[str] = Field(default_factory=list, max_length=12)
    video_url: str | None = Field(default=None, max_length=300, pattern=r"^https://\S+$")

    @field_validator("secondary_muscles", "equipment")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return sorted({t.strip().lower()[:40] for t in v if t.strip()})

    @field_validator("instructions")
    @classmethod
    def _steps(cls, v: list[str]) -> list[str]:
        return [s.strip()[:500] for s in v if s.strip()]


class ExerciseUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: Category | None = None
    primary_muscle: str | None = Field(default=None, min_length=2, max_length=40)
    secondary_muscles: list[str] | None = Field(default=None, max_length=8)
    equipment: list[str] | None = Field(default=None, max_length=8)
    difficulty: Difficulty | None = None
    is_unilateral: bool | None = None
    instructions: list[str] | None = Field(default=None, max_length=12)
    video_url: str | None = Field(default=None, max_length=300, pattern=r"^https://\S+$")
    status: Literal["active", "archived"] | None = None


# --- plan documents ------------------------------------------------------------------------


class DayExerciseIn(StrictModel):
    exercise_id: uuid.UUID
    sets: int = Field(ge=1, le=20)
    reps: str = Field(min_length=1, max_length=20, description='e.g. "8-10", "12", "45s", "AMRAP"')
    load: str | None = Field(default=None, max_length=40)
    rest_sec: int | None = Field(default=None, ge=0, le=900)
    tempo: str | None = Field(default=None, max_length=12)
    superset: str | None = Field(default=None, pattern=r"^[A-Z]$")
    notes: str | None = Field(default=None, max_length=300)
    alternative_exercise_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)


class WorkoutDayIn(StrictModel):
    title: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)
    est_duration_min: int | None = Field(default=None, ge=5, le=300)
    exercises: list[DayExerciseIn] = Field(max_length=30)


class WorkoutPlanDocIn(StrictModel):
    weeks: int = Field(default=4, ge=1, le=52)
    split_name: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    days: list[WorkoutDayIn] = Field(max_length=14)


class ExerciseRef(BaseModel):
    id: uuid.UUID
    name: str
    primary_muscle: str
    equipment: list[str]


class DayExerciseOut(BaseModel):
    id: uuid.UUID
    exercise: ExerciseRef
    position: int
    sets: int
    reps: str
    load: str | None
    rest_sec: int | None
    tempo: str | None
    superset: str | None
    notes: str | None
    alternatives: list[ExerciseRef]


class WorkoutDayOut(BaseModel):
    id: uuid.UUID
    day_index: int
    title: str
    notes: str | None
    est_duration_min: int | None
    exercises: list[DayExerciseOut]


class WorkoutVersionOut(BaseModel):
    id: uuid.UUID
    version_no: int
    status: Literal["draft", "published"]
    weeks: int
    split_name: str | None
    notes: str | None
    change_note: str | None
    published_at: datetime | None
    days: list[WorkoutDayOut]


class WorkoutVersionBrief(BaseModel):
    id: uuid.UUID
    version_no: int
    status: Literal["draft", "published"]
    change_note: str | None
    published_at: datetime | None
    active_assignments: int


class WorkoutPlanOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    goal: Goal
    level: Difficulty
    kind: PlanKind
    member_id: uuid.UUID | None
    member_name: str | None
    status: PlanStatus
    origin: Literal["manual", "ai_assisted"]
    current_version_id: uuid.UUID | None
    has_draft: bool
    days_per_week: int | None
    active_assignments: int
    updated_at: datetime


class WorkoutPlanDetailOut(WorkoutPlanOut):
    versions: list[WorkoutVersionBrief]
    editable: WorkoutVersionOut | None = Field(
        description="The draft if one exists, else the current version"
    )


class WorkoutPlanCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    goal: Goal = "general"
    level: Difficulty = "beginner"
    kind: PlanKind = "template"
    member_id: uuid.UUID | None = None


class WorkoutPlanUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    goal: Goal | None = None
    level: Difficulty | None = None


class WorkoutPublishBody(StrictModel):
    change_note: str | None = Field(default=None, max_length=300)
    move_active_assignments: bool = Field(
        default=False, description="Move members following an older version onto this one"
    )
    ai_reviewed: bool = Field(
        default=False,
        description="Required for AI-assisted plans: the publisher has reviewed the content",
    )


class WorkoutDuplicateBody(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    kind: PlanKind = "template"
    member_id: uuid.UUID | None = None


# --- assignments & logs --------------------------------------------------------------------


class WorkoutAssignBody(StrictModel):
    plan_id: uuid.UUID
    member_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    starts_on: date | None = None


class WorkoutAssignmentOut(BaseModel):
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
    workouts_last_30_days: int
    last_workout_on: date | None
    days_per_week: int


class WorkoutAssignResult(BaseModel):
    assigned: int
    replaced: int


class WorkoutEndBody(StrictModel):
    reason: str | None = Field(default=None, max_length=200)


class WorkoutSetIn(StrictModel):
    day_exercise_id: uuid.UUID
    exercise_id: uuid.UUID | None = Field(
        default=None, description="Defaults to the planned exercise"
    )
    set_no: int = Field(ge=1, le=20)
    reps: int | None = Field(default=None, ge=0, le=1000)
    weight_kg: Decimal | None = Field(default=None, ge=0, le=1000, decimal_places=2)
    duration_sec: int | None = Field(default=None, ge=0, le=36000)
    completed: bool = True


class WorkoutSetOut(BaseModel):
    day_exercise_id: uuid.UUID
    exercise_id: uuid.UUID
    set_no: int
    reps: int | None
    weight_kg: Decimal | None
    duration_sec: int | None
    completed: bool


class WorkoutLogOut(BaseModel):
    id: uuid.UUID
    day_id: uuid.UUID
    day_title: str
    performed_on: date
    started_at: datetime
    completed_at: datetime | None
    status: Literal["in_progress", "completed", "abandoned"]
    perceived_effort: int | None
    notes: str | None
    sets: list[WorkoutSetOut]


class WorkoutCompleteBody(StrictModel):
    perceived_effort: int | None = Field(default=None, ge=1, le=10)
    notes: str | None = Field(default=None, max_length=500)


class LastPerformance(BaseModel):
    exercise_id: uuid.UUID
    performed_on: date
    sets: list[WorkoutSetOut]


class MyWorkoutOut(BaseModel):
    assignment_id: uuid.UUID
    plan_name: str
    plan_origin: Literal["manual", "ai_assisted"]
    plan_description: str | None
    version: WorkoutVersionOut
    starts_on: date
    suggested_day_id: uuid.UUID | None
    active_log: WorkoutLogOut | None
    last_completed: dict[str, date]
    last_performance: list[LastPerformance]
    workouts_last_30_days: int


class TutorialVideo(BaseModel):
    provider: Literal["youtube", "link"]
    source: Literal["gym", "youtube_search"] = Field(
        description="gym = the exercise's own video; youtube_search = found automatically"
    )
    video_id: str | None
    embed_url: str | None
    watch_url: str
    thumbnail_url: str | None
    title: str | None
    channel: str | None


class ExerciseTutorialOut(BaseModel):
    exercise_id: uuid.UUID
    name: str
    category: str
    difficulty: str
    primary_muscle: str
    secondary_muscles: list[str]
    equipment: list[str]
    is_unilateral: bool
    instructions: list[str]
    video: TutorialVideo | None
    search_url: str = Field(description="YouTube search for tutorials on this exercise")
