"""Attendance rollups for peak-hour analytics (Phase 12, ADR-036).

Pure read models: every row is recomputed from ``attendance_records`` (voided visits excluded)
by ``rollup.rebuild_days``. Deleting both tables and rebuilding loses nothing.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    SmallInteger,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantMixin, UUIDPrimaryKeyMixin


class AttendanceHourlyStat(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """One branch-hour in the gym's local time. ``present_est`` counts visits overlapping the
    hour; a visit without a check-out is assumed to last the gym's assumed visit length."""

    __tablename__ = "attendance_hourly_stats"
    __table_args__ = (
        UniqueConstraint("gym_id", "branch_id", "local_date", "hour"),
        ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="CASCADE"
        ),
        CheckConstraint("hour BETWEEN 0 AND 23", name="hour"),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    hour: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    check_ins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_members: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_est: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_measured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AttendanceDailyStat(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "attendance_daily_stats"
    __table_args__ = (
        UniqueConstraint("gym_id", "branch_id", "local_date"),
        ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="CASCADE"
        ),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_ins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_members: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visits_with_checkout: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    measured_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
