"""Biometric devices, local agents, enrolments, raw punches and processed attendance (ADR-011,
ADR-035).

No fingerprint or face templates are ever stored: devices keep them; FitnessOS stores only the
device-side user reference and punch times. ``raw_attendance_events`` is append-only and
partitioned by month of ``punched_at``; attendance is re-derivable from it.
``integration_credentials`` is the one global table here: ingestion must find the gym from a
token or device serial before any tenant context exists. It holds hashes and ids only.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class IntegrationCredential(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Global routing/credential table (no RLS, no PII).

    kind=agent: ``lookup_key`` = sha256(token); kind=adms_serial: ``lookup_key`` = "sn:<SERIAL>";
    kind=whatsapp_phone (Phase 14): ``lookup_key`` = "wa:<phone_number_id>", subject = account.
    """

    __tablename__ = "integration_credentials"
    __table_args__ = (
        CheckConstraint("kind IN ('agent', 'adms_serial', 'whatsapp_phone')", name="kind"),
        Index(
            "uq_integration_credentials_live",
            "lookup_key",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lookup_key: Mapped[str] = mapped_column(String(80), nullable=False)
    hint: Mapped[str | None] = mapped_column(String(16))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _branch_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
    )


class IntegrationAgent(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "integration_agents"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        CheckConstraint("status IN ('active', 'disabled')", name="status"),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    version: Mapped[str | None] = mapped_column(String(20))
    hostname: Mapped[str | None] = mapped_column(String(80))
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))


class BiometricDevice(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "biometric_devices"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        ForeignKeyConstraint(
            ["gym_id", "agent_id"],
            ["integration_agents.gym_id", "integration_agents.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("connection_method IN ('adms_push', 'agent')", name="connection"),
        CheckConstraint("status IN ('active', 'disabled')", name="status"),
        CheckConstraint("direction_mode IN ('entry_only', 'in_out')", name="direction_mode"),
        CheckConstraint(
            "(connection_method = 'agent') = (agent_id IS NOT NULL)", name="agent_link"
        ),
        CheckConstraint(
            "connection_method <> 'adms_push' OR serial_no IS NOT NULL", name="adms_serial"
        ),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(60))
    model: Mapped[str | None] = mapped_column(String(60))
    firmware: Mapped[str | None] = mapped_column(String(60))
    serial_no: Mapped[str | None] = mapped_column(String(40))
    connection_method: Mapped[str] = mapped_column(String(16), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    direction_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="entry_only")
    # IANA zone the device clock runs in (NULL = the gym's zone).
    timezone: Mapped[str | None] = mapped_column(String(64))
    ip_allowlist: Mapped[list[str]] = mapped_column(
        ARRAY(String(45)), nullable=False, default=list, server_default=text("'{}'")
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'")
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))


class BiometricEnrollment(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """device user ref → member. ``device_id`` NULL = the ref means this member on every device."""

    __tablename__ = "biometric_enrollments"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "device_id"],
            ["biometric_devices.gym_id", "biometric_devices.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        Index(
            "uq_biometric_enrollments_ref",
            "gym_id",
            text("COALESCE(device_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "device_user_ref",
            unique=True,
        ),
    )

    device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    device_user_ref: Mapped[str] = mapped_column(String(40), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    consent_recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class RawAttendanceEvent(TenantMixin, Base):
    """Append-only punch log (partitioned by month of ``punched_at``; see migration 0011)."""

    __tablename__ = "raw_attendance_events"
    __table_args__ = (
        UniqueConstraint(
            "gym_id",
            "device_id",
            "device_user_ref",
            "punched_at",
            "direction",
            name="uq_raw_attendance_events_identity",
        ),
        ForeignKeyConstraint(
            ["gym_id", "device_id"],
            ["biometric_devices.gym_id", "biometric_devices.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("direction IN ('in', 'out', 'unknown')", name="direction"),
        CheckConstraint(
            "processing_status IN ('pending', 'processed', 'duplicate', 'unmapped', "
            "'invalid', 'ignored')",
            name="processing_status",
        ),
        CheckConstraint("source IN ('adms', 'agent')", name="source"),
        Index(
            "ix_raw_attendance_events_pending",
            "gym_id",
            "punched_at",
            postgresql_where=text("processing_status = 'pending'"),
        ),
        Index(
            "ix_raw_attendance_events_unmapped",
            "gym_id",
            "device_id",
            "device_user_ref",
            postgresql_where=text("processing_status = 'unmapped'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    punched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    device_user_ref: Mapped[str] = mapped_column(String(40), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False, default="unknown")
    verify_mode: Mapped[str | None] = mapped_column(String(16))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    processing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attendance_record_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    note: Mapped[str | None] = mapped_column(String(200))


class AttendanceRecord(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    """One visit. Device visits merge punches inside the duplicate window."""

    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("source IN ('device', 'manual')", name="source"),
        CheckConstraint("check_out_at IS NULL OR check_out_at >= check_in_at", name="order"),
        Index("ix_attendance_records_branch_time", "gym_id", "branch_id", "check_in_at"),
        Index("ix_attendance_records_member_time", "gym_id", "member_id", "check_in_at"),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    check_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    check_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_event_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default=text("'{}'")
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(String(200))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    void_reason: Mapped[str | None] = mapped_column(String(200))


class DeviceSyncLog(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "device_sync_logs"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'partial', 'error')", name="status"),
        Index("ix_device_sync_logs_device", "gym_id", "device_id", "started_at"),
        Index("ix_device_sync_logs_agent", "gym_id", "agent_id", "started_at"),
    )

    device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    events_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    events_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
