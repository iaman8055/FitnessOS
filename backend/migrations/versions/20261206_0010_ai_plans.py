"""Phase 10: AI prompt template registry (global) and generation requests (tenant, RLS).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "ai_prompt_templates",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("key", "version"),
    )

    op.create_table(
        "ai_generation_requests",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("member_id", UUID),
        sa.Column("requested_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("requested_by_gym_user", UUID),
        sa.Column("params", pg.JSONB(), nullable=False),
        sa.Column(
            "template_id", UUID, sa.ForeignKey("ai_prompt_templates.id", ondelete="RESTRICT")
        ),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(60)),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_redacted", pg.JSONB()),
        sa.Column("output", pg.JSONB()),
        sa.Column("validation_errors", pg.JSONB()),
        sa.Column("tokens_in", sa.Integer()),
        sa.Column("tokens_out", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column("created_plan_id", UUID),
        sa.Column("created_plan_version_id", UUID),
        sa.Column("started_at", TS),
        sa.Column("finished_at", TS),
        sa.Column("payload_purged_at", TS),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("kind IN ('workout', 'nutrition', 'alternatives')", name="kind"),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
    )
    op.create_index("ix_ai_generation_requests_gym_id", "ai_generation_requests", ["gym_id"])
    op.create_index(
        "ix_ai_generation_requests_month", "ai_generation_requests", ["gym_id", "created_at"]
    )
    op.create_index(
        "ix_ai_generation_requests_open",
        "ai_generation_requests",
        ["requested_by"],
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    for stmt in enable_tenant_rls_sql("ai_generation_requests"):
        op.execute(stmt)


def downgrade() -> None:
    for stmt in disable_tenant_rls_sql("ai_generation_requests"):
        op.execute(stmt)
    op.drop_table("ai_generation_requests")
    op.drop_table("ai_prompt_templates")
