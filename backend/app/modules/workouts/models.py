"""Exercise library, versioned workout plans, assignments and member workout logs (ADR-008).

Published versions are immutable: the service never edits them and DB triggers (migration 0008)
reject UPDATE/DELETE on a published version's days and exercises.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Exercise(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """``gym_id`` NULL = platform library (read-only to gyms); otherwise a gym's custom exercise.
    RLS: SELECT sees global + own gym rows; writes only own gym rows."""

    __tablename__ = "exercises"
    __tenant_scoped__ = True
    __table_args__ = (
        CheckConstraint(
            "category IN ('strength', 'cardio', 'mobility', 'core', 'plyometric')", name="category"
        ),
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')", name="difficulty"
        ),
        CheckConstraint("status IN ('active', 'archived')", name="status"),
        Index("ix_exercises_gym_id", "gym_id"),
    )

    gym_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    primary_muscle: Mapped[str] = mapped_column(String(40), nullable=False)
    secondary_muscles: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    equipment: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="beginner")
    is_unilateral: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    instructions: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'")
    )
    video_url: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class WorkoutPlan(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "workout_plans"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("kind IN ('template', 'member')", name="kind"),
        CheckConstraint("(kind = 'member') = (member_id IS NOT NULL)", name="member_kind"),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        CheckConstraint("origin IN ('manual', 'ai_assisted')", name="origin"),
        CheckConstraint(
            "goal IN ('strength', 'hypertrophy', 'fat_loss', 'endurance', 'general')", name="goal"
        ),
        CheckConstraint("level IN ('beginner', 'intermediate', 'advanced')", name="level"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    goal: Mapped[str] = mapped_column(String(16), nullable=False, default="general")
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="beginner")
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    member_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class WorkoutPlanVersion(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "workout_plan_versions"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("plan_id", "version_no"),
        ForeignKeyConstraint(
            ["gym_id", "plan_id"], ["workout_plans.gym_id", "workout_plans.id"], ondelete="CASCADE"
        ),
        CheckConstraint("status IN ('draft', 'published')", name="status"),
        CheckConstraint("weeks BETWEEN 1 AND 52", name="weeks"),
        Index(
            "uq_workout_plan_versions_draft",
            "plan_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    split_name: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    change_note: Mapped[str | None] = mapped_column(String(300))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class WorkoutDay(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "workout_days"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("version_id", "day_index"),
        ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["workout_plan_versions.gym_id", "workout_plan_versions.id"],
            ondelete="CASCADE",
        ),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    est_duration_min: Mapped[int | None] = mapped_column(Integer)


class WorkoutDayExercise(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "workout_day_exercises"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("day_id", "position"),
        ForeignKeyConstraint(
            ["gym_id", "day_id"], ["workout_days.gym_id", "workout_days.id"], ondelete="CASCADE"
        ),
        CheckConstraint("sets BETWEEN 1 AND 20", name="sets"),
        CheckConstraint("rest_sec IS NULL OR rest_sec BETWEEN 0 AND 900", name="rest"),
        Index("ix_workout_day_exercises_version", "gym_id", "version_id"),
    )

    day_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    sets: Mapped[int] = mapped_column(Integer, nullable=False)
    reps: Mapped[str] = mapped_column(String(20), nullable=False)  # "8-10", "12", "45s", "AMRAP"
    load: Mapped[str | None] = mapped_column(String(40))  # "60 kg", "RPE 8", "70% 1RM"
    rest_sec: Mapped[int | None] = mapped_column(Integer)
    tempo: Mapped[str | None] = mapped_column(String(12))
    superset: Mapped[str | None] = mapped_column(String(2))
    notes: Mapped[str | None] = mapped_column(String(300))
    alternative_exercise_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default=text("'{}'")
    )


class WorkoutAssignment(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """A member following one published version. History is kept (ended, never deleted)."""

    __tablename__ = "workout_assignments"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "plan_id"], ["workout_plans.gym_id", "workout_plans.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["workout_plan_versions.gym_id", "workout_plan_versions.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="dates"),
        Index(
            "uq_workout_assignments_active",
            "gym_id",
            "member_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(200))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class WorkoutLog(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "workout_logs"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "assignment_id"],
            ["workout_assignments.gym_id", "workout_assignments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["gym_id", "day_id"], ["workout_days.gym_id", "workout_days.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("status IN ('in_progress', 'completed', 'abandoned')", name="status"),
        CheckConstraint(
            "perceived_effort IS NULL OR perceived_effort BETWEEN 1 AND 10", name="rpe"
        ),
        Index("ix_workout_logs_member", "gym_id", "member_id", "performed_on"),
    )

    assignment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    day_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    performed_on: Mapped[date] = mapped_column(Date, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_progress")
    perceived_effort: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(500))


class WorkoutSetLog(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "workout_set_logs"
    __table_args__ = (
        UniqueConstraint("log_id", "day_exercise_id", "set_no"),
        ForeignKeyConstraint(
            ["gym_id", "log_id"], ["workout_logs.gym_id", "workout_logs.id"], ondelete="CASCADE"
        ),
        CheckConstraint("set_no BETWEEN 1 AND 20", name="set_no"),
        CheckConstraint("reps IS NULL OR reps BETWEEN 0 AND 1000", name="reps"),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 0 AND 1000", name="weight"),
    )

    log_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    day_exercise_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # The exercise actually performed (an approved alternative may replace the planned one).
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
    )
    set_no: Mapped[int] = mapped_column(Integer, nullable=False)
    reps: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    duration_sec: Mapped[int | None] = mapped_column(Integer)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
