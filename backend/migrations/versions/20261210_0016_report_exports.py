"""Phase 16: report export jobs. Gym exports sit under tenant RLS; platform exports have a NULL
``gym_id`` so no tenant policy matches them (ADR-040).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "report_exports",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="CASCADE")),
        sa.Column("scope", sa.String(8), nullable=False),
        sa.Column("report_key", sa.String(48), nullable=False),
        sa.Column("format", sa.String(4), nullable=False),
        sa.Column("params", pg.JSONB, nullable=False),
        sa.Column("sort", sa.String(48)),
        sa.Column("sort_desc", sa.Boolean),
        sa.Column("branch_scope", pg.ARRAY(UUID)),
        sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("row_count", sa.Integer),
        sa.Column("object_key", sa.String(300)),
        sa.Column("size_bytes", sa.BigInteger),
        sa.Column("error", sa.String(300)),
        sa.Column("requested_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("started_at", TS),
        sa.Column("finished_at", TS),
        sa.Column("expires_at", TS),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("scope IN ('gym', 'platform')", name="scope"),
        sa.CheckConstraint("format IN ('csv', 'pdf')", name="format"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'ready', 'failed', 'expired')", name="status"
        ),
        sa.CheckConstraint("(scope = 'gym') = (gym_id IS NOT NULL)", name="scope_gym"),
    )
    op.create_index(
        "ix_report_exports_requester", "report_exports", ["gym_id", "requested_by", "created_at"]
    )
    op.create_index("ix_report_exports_expiry", "report_exports", ["status", "expires_at"])
    for stmt in enable_tenant_rls_sql("report_exports"):
        op.execute(stmt)


def downgrade() -> None:
    for stmt in disable_tenant_rls_sql("report_exports"):
        op.execute(stmt)
    op.drop_table("report_exports")
