"""Phase 3: gym profile columns, branches, files, support sessions.

Existing gyms get a "Main" branch. The backfill runs before RLS is enabled on ``branches``
(the migration role is subject to FORCE RLS like everyone else).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    # --- gyms profile -------------------------------------------------------------------
    op.add_column("gyms", sa.Column("legal_name", sa.String(200)))
    op.add_column("gyms", sa.Column("country", sa.String(2), server_default="IN", nullable=False))
    op.add_column("gyms", sa.Column("currency", sa.String(3), server_default="INR", nullable=False))
    op.add_column("gyms", sa.Column("contact_email", pg.CITEXT()))
    op.add_column("gyms", sa.Column("contact_phone", sa.String(16)))
    op.add_column("gyms", sa.Column("logo_file_id", UUID))
    op.add_column(
        "gyms",
        sa.Column("settings", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )
    op.add_column("gyms", sa.Column("status_reason", sa.Text()))
    op.add_column("gyms", sa.Column("status_changed_at", TS))
    op.add_column(
        "gyms", sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))
    )
    op.execute(
        "ALTER TABLE gyms ADD CONSTRAINT ck_gyms_country_format CHECK (country ~ '^[A-Z]{2}$')"
    )
    op.execute(
        "ALTER TABLE gyms ADD CONSTRAINT ck_gyms_currency_format CHECK (currency ~ '^[A-Z]{3}$')"
    )
    op.create_index("ix_gyms_status", "gyms", ["status"])
    op.create_index("ix_gyms_created_at", "gyms", ["created_at"])

    # --- branches -----------------------------------------------------------------------
    op.create_table(
        "branches",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("address_line1", sa.String(200)),
        sa.Column("address_line2", sa.String(200)),
        sa.Column("city", sa.String(100)),
        sa.Column("state", sa.String(100)),
        sa.Column("postal_code", sa.String(12)),
        sa.Column("phone", sa.String(16)),
        sa.Column(
            "opening_hours", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("gym_id", "code"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="status"),
        sa.CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9-]{0,15}$'", name="code_format"),
    )
    op.create_index("ix_branches_gym_id", "branches", ["gym_id"])
    # gen_random_uuid() (v4) is fine for this one-off backfill; the app generates UUIDv7.
    op.execute(
        "INSERT INTO branches (id, gym_id, name, code) "
        "SELECT gen_random_uuid(), id, 'Main', 'MAIN' FROM gyms"
    )
    for stmt in enable_tenant_rls_sql("branches"):
        op.execute(stmt)

    # --- files --------------------------------------------------------------------------
    op.create_table(
        "files",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("object_key", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("original_name", sa.String(255)),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("uploaded_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("object_key"),
        sa.CheckConstraint("status IN ('pending', 'ready', 'rejected')", name="status"),
        sa.CheckConstraint("purpose IN ('gym_logo')", name="purpose"),
        sa.CheckConstraint("size_bytes > 0", name="size_positive"),
    )
    op.create_index("ix_files_gym_id", "files", ["gym_id"])
    for stmt in enable_tenant_rls_sql("files"):
        op.execute(stmt)

    # --- support sessions ---------------------------------------------------------------
    op.create_table(
        "support_sessions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "admin_user_id", UUID, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("ended_at", TS),
        sa.Column("end_reason", sa.String(32)),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("mode IN ('read', 'write')", name="mode"),
        sa.CheckConstraint("expires_at > created_at", name="expiry_after_start"),
    )
    op.create_index("ix_support_sessions_admin_user_id", "support_sessions", ["admin_user_id"])
    op.create_index("ix_support_sessions_gym_id", "support_sessions", ["gym_id"])

    op.add_column(
        "auth_sessions",
        sa.Column(
            "support_session_id", UUID, sa.ForeignKey("support_sessions.id", ondelete="SET NULL")
        ),
    )
    op.add_column("audit_logs", sa.Column("support_session_id", UUID))


def downgrade() -> None:
    op.drop_column("audit_logs", "support_session_id")
    op.drop_column("auth_sessions", "support_session_id")
    op.drop_table("support_sessions")
    for table in ("files", "branches"):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    op.drop_index("ix_gyms_created_at", "gyms")
    op.drop_index("ix_gyms_status", "gyms")
    op.execute("ALTER TABLE gyms DROP CONSTRAINT ck_gyms_currency_format")
    op.execute("ALTER TABLE gyms DROP CONSTRAINT ck_gyms_country_format")
    for column in (
        "created_by",
        "status_changed_at",
        "status_reason",
        "settings",
        "logo_file_id",
        "contact_phone",
        "contact_email",
        "currency",
        "country",
        "legal_name",
    ):
        op.drop_column("gyms", column)
