"""Membership plans, member subscriptions (with plan-term snapshots, ADR-009), freezes,
status history and renewal reminder rules. Dates are gym-local calendar dates."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    CreatedAtMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class DurationUnit(StrEnum):
    DAY = "day"
    MONTH = "month"


class SubscriptionState(StrEnum):
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    FROZEN = "frozen"
    GRACE = "grace"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


LIVE_STATES = (
    SubscriptionState.SCHEDULED,
    SubscriptionState.ACTIVE,
    SubscriptionState.FROZEN,
    SubscriptionState.GRACE,
)


class MembershipPlan(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "membership_plans"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        CheckConstraint("duration_value > 0", name="duration_positive"),
        CheckConstraint("duration_unit IN ('day', 'month')", name="duration_unit"),
        CheckConstraint("price_minor >= 0 AND registration_fee_minor >= 0", name="money"),
        CheckConstraint("freeze_max_days >= 0 AND freeze_max_times >= 0", name="freeze"),
        CheckConstraint("grace_days BETWEEN 0 AND 60", name="grace"),
        CheckConstraint("status IN ('active', 'archived')", name="status"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    duration_value: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_unit: Mapped[str] = mapped_column(String(8), nullable=False)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    registration_fee_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    freeze_max_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    freeze_max_times: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    grace_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    includes_pt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    pt_sessions: Mapped[int | None] = mapped_column(Integer)
    # NULL = sold at every branch.
    branch_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(UUID(as_uuid=True)))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MemberSubscription(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """One membership term. Plan terms are snapshotted, so editing a plan never rewrites past
    contracts or revenue."""

    __tablename__ = "member_subscriptions"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["membership_plans.gym_id", "membership_plans.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("end_date >= start_date", name="dates"),
        CheckConstraint("amount_due_minor >= 0 AND discount_minor >= 0", name="money"),
        CheckConstraint(
            "status IN ('scheduled', 'active', 'frozen', 'grace', 'expired', 'cancelled')",
            name="status",
        ),
        Index("ix_member_subscriptions_member_id", "gym_id", "member_id"),
        Index("ix_member_subscriptions_end_date", "gym_id", "end_date"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # --- snapshot of plan terms at sale ---
    plan_name: Mapped[str] = mapped_column(String(80), nullable=False)
    duration_value: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_unit: Mapped[str] = mapped_column(String(8), nullable=False)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    registration_fee_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    freeze_max_days: Mapped[int] = mapped_column(Integer, nullable=False)
    freeze_max_times: Mapped[int] = mapped_column(Integer, nullable=False)
    grace_days: Mapped[int] = mapped_column(Integer, nullable=False)
    # --- the term ---
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    discount_reason: Mapped[str | None] = mapped_column(String(200))
    amount_due_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    # Includes freeze extensions.
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    freeze_days_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    freezes_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    renewed_from_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MembershipFreeze(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "membership_freezes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("end_date >= start_date", name="dates"),
        Index("ix_membership_freezes_subscription_id", "subscription_id"),
    )

    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200))
    ended_early_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MembershipStatusHistory(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "membership_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="CASCADE",
        ),
        Index("ix_membership_status_history_subscription_id", "subscription_id"),
    )

    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class ReminderRule(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Remind before (negative) or after (positive) the membership end date."""

    __tablename__ = "reminder_rules"
    __table_args__ = (
        UniqueConstraint("gym_id", "offset_days"),
        CheckConstraint("offset_days BETWEEN -60 AND 60", name="offset"),
    )

    offset_days: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
