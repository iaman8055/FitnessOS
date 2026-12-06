"""Fitness profiles, body metrics, foods, nutrition targets, versioned nutrition plans (meals with
approved alternative options), assignments and daily member logs.

Published plan versions are immutable (DB triggers, migration 0009), like workouts (ADR-032).
Macro values on plan items and log rows are snapshots, so editing a food never rewrites history.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin

N = Numeric(7, 1)


def _member_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
    )


class MemberFitnessProfile(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "member_fitness_profiles"
    __table_args__ = (
        UniqueConstraint("gym_id", "member_id"),
        _member_fk(),
        CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 100 AND 250", name="height"),
        CheckConstraint(
            "activity_level IN ('sedentary', 'light', 'moderate', 'active', 'very_active')",
            name="activity",
        ),
        CheckConstraint("goal IN ('fat_loss', 'maintenance', 'muscle_gain')", name="goal"),
        CheckConstraint(
            "dietary_preference IS NULL OR "
            "dietary_preference IN ('veg', 'vegan', 'eggetarian', 'non_veg', 'jain')",
            name="diet",
        ),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    activity_level: Mapped[str] = mapped_column(String(16), nullable=False, default="light")
    goal: Mapped[str] = mapped_column(String(16), nullable=False, default="maintenance")
    dietary_preference: Mapped[str | None] = mapped_column(String(16))
    food_restrictions: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    allergies: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    # Coded flags only (no free-text medical notes): pregnancy, lactation, diabetes, ...
    medical_flags: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=list, server_default=text("'{}'")
    )
    health_data_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class BodyMetric(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "body_metrics"
    __table_args__ = (
        _member_fk(),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 20 AND 350", name="weight"),
        CheckConstraint("body_fat_pct IS NULL OR body_fat_pct BETWEEN 2 AND 70", name="body_fat"),
        CheckConstraint("source IN ('member', 'staff')", name="source"),
        Index("ix_body_metrics_member", "gym_id", "member_id", "measured_on"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    measured_on: Mapped[date] = mapped_column(Date, nullable=False)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    body_fat_pct: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    waist_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    hip_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    chest_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    arm_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    thigh_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    notes: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Food(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """``gym_id`` NULL = global library (read-only to gyms). Values per 100 g."""

    __tablename__ = "foods"
    __tenant_scoped__ = True
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="status"),
        CheckConstraint(
            "kcal >= 0 AND protein_g >= 0 AND carbs_g >= 0 AND fat_g >= 0 AND fiber_g >= 0",
            name="macros",
        ),
        CheckConstraint("serving_grams > 0", name="serving"),
        Index("ix_foods_gym_id", "gym_id"),
    )

    gym_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    diet_tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), nullable=False, default=list, server_default=text("'{}'")
    )
    serving_name: Mapped[str] = mapped_column(String(60), nullable=False)
    serving_grams: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    kcal: Mapped[Decimal] = mapped_column(N, nullable=False)
    protein_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    carbs_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fat_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fiber_g: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NutritionTarget(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """The member's current daily targets: calculated (with snapshot) or set manually."""

    __tablename__ = "nutrition_targets"
    __table_args__ = (
        UniqueConstraint("gym_id", "member_id"),
        _member_fk(),
        CheckConstraint("source IN ('calculated', 'manual')", name="source"),
        CheckConstraint("kcal BETWEEN 800 AND 6000", name="kcal"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    kcal: Mapped[int] = mapped_column(Integer, nullable=False)
    protein_g: Mapped[int] = mapped_column(Integer, nullable=False)
    carbs_g: Mapped[int] = mapped_column(Integer, nullable=False)
    fat_g: Mapped[int] = mapped_column(Integer, nullable=False)
    fiber_g: Mapped[int | None] = mapped_column(Integer)
    calc_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(String(300))
    set_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NutritionPlan(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "nutrition_plans"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _member_fk(),
        CheckConstraint("kind IN ('template', 'member')", name="kind"),
        CheckConstraint("(kind = 'member') = (member_id IS NOT NULL)", name="member_kind"),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        CheckConstraint("origin IN ('manual', 'ai_assisted')", name="origin"),
        CheckConstraint(
            "diet IS NULL OR diet IN ('veg', 'vegan', 'eggetarian', 'non_veg', 'jain')", name="diet"
        ),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    diet: Mapped[str | None] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    member_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NutritionPlanVersion(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "nutrition_plan_versions"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("plan_id", "version_no"),
        ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["nutrition_plans.gym_id", "nutrition_plans.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('draft', 'published')", name="status"),
        Index(
            "uq_nutrition_plan_versions_draft",
            "plan_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    # Optional daily targets the plan is designed for (shown next to the member's own targets).
    kcal_target: Mapped[int | None] = mapped_column(Integer)
    protein_target_g: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    change_note: Mapped[str | None] = mapped_column(String(300))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NutritionMeal(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "nutrition_meals"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("version_id", "position"),
        ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["nutrition_plan_versions.gym_id", "nutrition_plan_versions.id"],
            ondelete="CASCADE",
        ),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    time_of_day: Mapped[str | None] = mapped_column(String(5))  # "07:30"
    notes: Mapped[str | None] = mapped_column(String(300))


class NutritionMealOption(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Position 1 is the planned option; the others are trainer-approved alternatives."""

    __tablename__ = "nutrition_meal_options"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("meal_id", "position"),
        ForeignKeyConstraint(
            ["gym_id", "meal_id"],
            ["nutrition_meals.gym_id", "nutrition_meals.id"],
            ondelete="CASCADE",
        ),
    )

    meal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)


class NutritionOptionItem(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "nutrition_option_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "option_id"],
            ["nutrition_meal_options.gym_id", "nutrition_meal_options.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("grams > 0 AND grams <= 2000", name="grams"),
        Index("ix_nutrition_option_items_option", "option_id"),
    )

    option_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    food_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("foods.id", ondelete="RESTRICT"), nullable=False
    )
    food_name: Mapped[str] = mapped_column(String(120), nullable=False)
    grams: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    kcal: Mapped[Decimal] = mapped_column(N, nullable=False)
    protein_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    carbs_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fat_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fiber_g: Mapped[Decimal] = mapped_column(N, nullable=False)


class NutritionAssignment(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "nutrition_assignments"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["nutrition_plans.gym_id", "nutrition_plans.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["nutrition_plan_versions.gym_id", "nutrition_plan_versions.id"],
            ondelete="RESTRICT",
        ),
        _member_fk(),
        Index(
            "uq_nutrition_assignments_active",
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
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(200))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NutritionLog(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "nutrition_logs"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("gym_id", "member_id", "log_date"),
        _member_fk(),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    log_date: Mapped[date] = mapped_column(Date, nullable=False)
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class NutritionLogMeal(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """What the member actually did for one planned meal. The plan itself is never changed."""

    __tablename__ = "nutrition_log_meals"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("log_id", "meal_id"),
        ForeignKeyConstraint(
            ["gym_id", "log_id"], ["nutrition_logs.gym_id", "nutrition_logs.id"], ondelete="CASCADE"
        ),
        CheckConstraint("choice IN ('planned', 'alternative', 'custom', 'skipped')", name="choice"),
        CheckConstraint("portion BETWEEN 0.25 AND 3", name="portion"),
    )

    log_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    meal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    choice: Mapped[str] = mapped_column(String(16), nullable=False)
    option_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    portion: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("1"))
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    kcal: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    protein_g: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    carbs_g: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    fat_g: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    fiber_g: Mapped[Decimal] = mapped_column(N, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NutritionLogItem(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Foods eaten instead of the plan (choice = custom)."""

    __tablename__ = "nutrition_log_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "log_meal_id"],
            ["nutrition_log_meals.gym_id", "nutrition_log_meals.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("grams > 0 AND grams <= 2000", name="grams"),
    )

    log_meal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    food_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("foods.id", ondelete="RESTRICT"), nullable=False
    )
    food_name: Mapped[str] = mapped_column(String(120), nullable=False)
    grams: Mapped[Decimal] = mapped_column(Numeric(6, 1), nullable=False)
    kcal: Mapped[Decimal] = mapped_column(N, nullable=False)
    protein_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    carbs_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fat_g: Mapped[Decimal] = mapped_column(N, nullable=False)
    fiber_g: Mapped[Decimal] = mapped_column(N, nullable=False)
