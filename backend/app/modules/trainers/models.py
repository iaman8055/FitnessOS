"""Trainer profiles, trainer ↔ member assignments and the optional PT session schedule.
Trainers are gym_users of kind ``trainer``; the profile row is created on first edit."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class TrainerProfile(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "trainer_profiles"
    __table_args__ = (
        UniqueConstraint("gym_id", "gym_user_id"),
        ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="CASCADE"
        ),
    )

    gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    bio: Mapped[str | None] = mapped_column(Text)
    specializations: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    # [{"name": "ACE CPT", "issuer": "ACE", "year": 2021}]
    certifications: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    branch_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(UUID(as_uuid=True)))
    accepting_clients: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class TrainerAssignment(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """History is kept: ending an assignment sets ``ends_on``; rows are never deleted."""

    __tablename__ = "trainer_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "trainer_gym_user_id"],
            ["gym_users.gym_id", "gym_users.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("role IN ('primary', 'secondary')", name="role"),
        CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="dates"),
        Index(
            "uq_trainer_assignments_primary",
            "gym_id",
            "member_id",
            unique=True,
            postgresql_where=text("ends_on IS NULL AND role = 'primary'"),
        ),
        Index(
            "uq_trainer_assignments_active_pair",
            "gym_id",
            "trainer_gym_user_id",
            "member_id",
            unique=True,
            postgresql_where=text("ends_on IS NULL"),
        ),
        Index("ix_trainer_assignments_trainer", "gym_id", "trainer_gym_user_id"),
    )

    trainer_gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date)
    end_reason: Mapped[str | None] = mapped_column(String(200))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class TrainerSession(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "trainer_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "trainer_gym_user_id"],
            ["gym_users.gym_id", "gym_users.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("ends_at > starts_at", name="times"),
        CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled', 'no_show')", name="status"
        ),
        Index("ix_trainer_sessions_trainer_time", "gym_id", "trainer_gym_user_id", "starts_at"),
        Index("ix_trainer_sessions_member", "gym_id", "member_id", "starts_at"),
    )

    trainer_gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
