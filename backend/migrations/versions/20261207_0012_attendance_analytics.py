"""Phase 12: attendance rollups for peak-hour analytics (hourly + daily, per branch).

Both tables are read models rebuilt from attendance_records (ADR-036). Existing records are
backfilled by ``python -m app.scripts.rebuild_attendance_stats`` (runs through RLS as each gym),
not here: attendance_records is FORCE RLS, so a migration-owner query would see no rows.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = ("attendance_hourly_stats", "attendance_daily_stats")


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id", UUID, nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
    ]


def _branch_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="CASCADE"
    )


def upgrade() -> None:
    op.create_table(
        "attendance_hourly_stats",
        *_common(),
        sa.Column("hour", sa.SmallInteger(), nullable=False),
        sa.Column("check_ins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unique_members", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("present_est", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("present_measured", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("computed_at", TS, nullable=False),
        sa.UniqueConstraint("gym_id", "branch_id", "local_date", "hour"),
        _branch_fk(),
        sa.CheckConstraint("hour BETWEEN 0 AND 23", name="hour"),
    )
    op.create_table(
        "attendance_daily_stats",
        *_common(),
        sa.Column("check_ins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unique_members", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("visits_with_checkout", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("measured_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("computed_at", TS, nullable=False),
        sa.UniqueConstraint("gym_id", "branch_id", "local_date"),
        _branch_fk(),
    )
    for table in TABLES:
        op.create_index(f"ix_{table}_gym_id", table, ["gym_id"])
        op.create_index(f"ix_{table}_gym_date", table, ["gym_id", "local_date"])

    for table in TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
