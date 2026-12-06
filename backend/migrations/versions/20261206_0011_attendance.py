"""Phase 11: biometric devices, local agents, credentials routing (global), enrolments,
raw punches (append-only, partitioned by month of punched_at), attendance records, sync logs.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-06
"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TENANT_TABLES = (
    "integration_agents",
    "biometric_devices",
    "biometric_enrollments",
    "raw_attendance_events",
    "attendance_records",
    "device_sync_logs",
)
# Monthly partitions created up front; later months land in the DEFAULT partition until an
# operator adds more (KNOWN_ISSUES KI-26). The runtime role doesn't own the table.
FIRST_MONTH, MONTHS = date(2026, 1, 1), 60


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _gym() -> sa.Column:
    return sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False)


def _branch_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
    )


def _month(i: int) -> date:
    y, m = divmod(FIRST_MONTH.month - 1 + i, 12)
    return date(FIRST_MONTH.year + y, m + 1, 1)


def upgrade() -> None:
    op.create_table(
        "integration_credentials",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("subject_id", UUID, nullable=False),
        sa.Column("lookup_key", sa.String(80), nullable=False),
        sa.Column("hint", sa.String(16)),
        sa.Column("last_used_at", TS),
        sa.Column("revoked_at", TS),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('agent', 'adms_serial')", name="kind"),
    )
    op.create_index(
        "uq_integration_credentials_live",
        "integration_credentials",
        ["lookup_key"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index("ix_integration_credentials_subject", "integration_credentials", ["subject_id"])

    op.create_table(
        "integration_agents",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("branch_id", UUID, nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("version", sa.String(20)),
        sa.Column("hostname", sa.String(80)),
        sa.Column("last_heartbeat_at", TS),
        sa.Column("last_error", sa.String(300)),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="status"),
    )

    op.create_table(
        "biometric_devices",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("branch_id", UUID, nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("manufacturer", sa.String(60)),
        sa.Column("model", sa.String(60)),
        sa.Column("firmware", sa.String(60)),
        sa.Column("serial_no", sa.String(40)),
        sa.Column("connection_method", sa.String(16), nullable=False),
        sa.Column("agent_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("direction_mode", sa.String(16), nullable=False, server_default="entry_only"),
        sa.Column("timezone", sa.String(64)),
        sa.Column(
            "ip_allowlist", pg.ARRAY(sa.String(45)), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("settings", pg.JSONB(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("last_seen_at", TS),
        sa.Column("last_sync_at", TS),
        sa.Column("last_error", sa.String(300)),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        sa.ForeignKeyConstraint(
            ["gym_id", "agent_id"],
            ["integration_agents.gym_id", "integration_agents.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("connection_method IN ('adms_push', 'agent')", name="connection"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="status"),
        sa.CheckConstraint("direction_mode IN ('entry_only', 'in_out')", name="direction_mode"),
        sa.CheckConstraint(
            "(connection_method = 'agent') = (agent_id IS NOT NULL)", name="agent_link"
        ),
        sa.CheckConstraint(
            "connection_method <> 'adms_push' OR serial_no IS NOT NULL", name="adms_serial"
        ),
    )

    op.create_table(
        "biometric_enrollments",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("device_id", UUID),
        sa.Column("device_user_ref", sa.String(40), nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("consent_recorded_at", TS, nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "device_id"],
            ["biometric_devices.gym_id", "biometric_devices.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_biometric_enrollments_ref ON biometric_enrollments "
        "(gym_id, COALESCE(device_id, '00000000-0000-0000-0000-000000000000'::uuid), device_user_ref)"
    )
    op.create_index(
        "ix_biometric_enrollments_member", "biometric_enrollments", ["gym_id", "member_id"]
    )

    op.create_table(
        "raw_attendance_events",
        sa.Column("id", UUID, nullable=False),
        _gym(),
        sa.Column("punched_at", TS, nullable=False),
        sa.Column("device_id", UUID, nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("device_user_ref", sa.String(40), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False, server_default="unknown"),
        sa.Column("verify_mode", sa.String(16)),
        sa.Column("payload", pg.JSONB()),
        sa.Column("received_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("processing_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("processed_at", TS),
        sa.Column("attendance_record_id", UUID),
        sa.Column("note", sa.String(200)),
        sa.PrimaryKeyConstraint("id", "punched_at"),
        sa.UniqueConstraint(
            "gym_id",
            "device_id",
            "device_user_ref",
            "punched_at",
            "direction",
            name="uq_raw_attendance_events_identity",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "device_id"],
            ["biometric_devices.gym_id", "biometric_devices.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("direction IN ('in', 'out', 'unknown')", name="direction"),
        sa.CheckConstraint(
            "processing_status IN ('pending', 'processed', 'duplicate', 'unmapped', 'invalid', 'ignored')",
            name="processing_status",
        ),
        sa.CheckConstraint("source IN ('adms', 'agent')", name="source"),
        postgresql_partition_by="RANGE (punched_at)",
    )
    for i in range(MONTHS):
        start, end = _month(i), _month(i + 1)
        op.execute(
            f"CREATE TABLE raw_attendance_events_{start:%Y_%m} PARTITION OF raw_attendance_events "
            f"FOR VALUES FROM ('{start}') TO ('{end}')"
        )
    op.execute(
        "CREATE TABLE raw_attendance_events_default PARTITION OF raw_attendance_events DEFAULT"
    )
    op.create_index(
        "ix_raw_attendance_events_pending",
        "raw_attendance_events",
        ["gym_id", "punched_at"],
        postgresql_where=sa.text("processing_status = 'pending'"),
    )
    op.create_index(
        "ix_raw_attendance_events_unmapped",
        "raw_attendance_events",
        ["gym_id", "device_id", "device_user_ref"],
        postgresql_where=sa.text("processing_status = 'unmapped'"),
    )

    op.create_table(
        "attendance_records",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("branch_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("check_in_at", TS, nullable=False),
        sa.Column("check_out_at", TS),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("device_id", UUID),
        sa.Column(
            "source_event_ids", pg.ARRAY(UUID), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("note", sa.String(200)),
        sa.Column("voided_at", TS),
        sa.Column("voided_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("void_reason", sa.String(200)),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("gym_id", "id"),
        _branch_fk(),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("source IN ('device', 'manual')", name="source"),
        sa.CheckConstraint("check_out_at IS NULL OR check_out_at >= check_in_at", name="order"),
    )
    op.create_index(
        "ix_attendance_records_branch_time",
        "attendance_records",
        ["gym_id", "branch_id", "check_in_at"],
    )
    op.create_index(
        "ix_attendance_records_member_time",
        "attendance_records",
        ["gym_id", "member_id", "check_in_at"],
    )
    op.create_index(
        "ix_attendance_records_local_date", "attendance_records", ["gym_id", "local_date"]
    )

    op.create_table(
        "device_sync_logs",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("device_id", UUID),
        sa.Column("agent_id", UUID),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("finished_at", TS),
        sa.Column("events_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("events_new", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint("status IN ('ok', 'partial', 'error')", name="status"),
    )
    op.create_index(
        "ix_device_sync_logs_device", "device_sync_logs", ["gym_id", "device_id", "started_at"]
    )
    op.create_index(
        "ix_device_sync_logs_agent", "device_sync_logs", ["gym_id", "agent_id", "started_at"]
    )

    for table in TENANT_TABLES:
        op.create_index(f"ix_{table}_gym_id", table, ["gym_id"])
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)
    # Raw punches are append-only for the runtime role except processing columns and
    # retention deletes; UPDATE of identity columns is blocked by a trigger.
    op.execute(
        """
        CREATE FUNCTION fos_raw_event_identity_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.gym_id <> OLD.gym_id OR NEW.device_id <> OLD.device_id
             OR NEW.device_user_ref <> OLD.device_user_ref OR NEW.punched_at <> OLD.punched_at
             OR NEW.direction <> OLD.direction OR NEW.received_at <> OLD.received_at THEN
            RAISE EXCEPTION 'raw attendance events are append-only' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER raw_attendance_events_identity BEFORE UPDATE ON raw_attendance_events "
        "FOR EACH ROW EXECUTE FUNCTION fos_raw_event_identity_guard()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS raw_attendance_events_identity ON raw_attendance_events")
    op.execute("DROP FUNCTION IF EXISTS fos_raw_event_identity_guard()")
    for table in reversed(TENANT_TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    op.drop_table("integration_credentials")
