"""Phase 7: trainer profiles, assignments, PT sessions; member note visibility.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = ("trainer_profiles", "trainer_assignments", "trainer_sessions")


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
    ]


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.add_column(
        "member_notes",
        sa.Column("visibility", sa.String(16), nullable=False, server_default="staff"),
    )
    op.execute(
        "ALTER TABLE member_notes ADD CONSTRAINT ck_member_notes_visibility "
        "CHECK (visibility IN ('staff', 'trainer'))"
    )

    op.create_table(
        "trainer_profiles",
        *_common(),
        sa.Column("gym_user_id", UUID, nullable=False),
        sa.Column("bio", sa.Text()),
        sa.Column(
            "specializations",
            pg.ARRAY(sa.String(40)),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "certifications", pg.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("branch_ids", pg.ARRAY(UUID)),
        sa.Column("accepting_clients", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.UniqueConstraint("gym_id", "gym_user_id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_trainer_profiles_gym_id", "trainer_profiles", ["gym_id"])

    op.create_table(
        "trainer_assignments",
        *_common(),
        sa.Column("trainer_gym_user_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date()),
        sa.Column("end_reason", sa.String(200)),
        sa.Column("assigned_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.ForeignKeyConstraint(
            ["gym_id", "trainer_gym_user_id"],
            ["gym_users.gym_id", "gym_users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("role IN ('primary', 'secondary')", name="role"),
        sa.CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="dates"),
    )
    op.create_index("ix_trainer_assignments_gym_id", "trainer_assignments", ["gym_id"])
    op.create_index(
        "ix_trainer_assignments_trainer", "trainer_assignments", ["gym_id", "trainer_gym_user_id"]
    )
    op.create_index(
        "uq_trainer_assignments_primary",
        "trainer_assignments",
        ["gym_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("ends_on IS NULL AND role = 'primary'"),
    )
    op.create_index(
        "uq_trainer_assignments_active_pair",
        "trainer_assignments",
        ["gym_id", "trainer_gym_user_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("ends_on IS NULL"),
    )

    op.create_table(
        "trainer_sessions",
        *_common(),
        sa.Column("trainer_gym_user_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("branch_id", UUID),
        sa.Column("starts_at", TS, nullable=False),
        sa.Column("ends_at", TS, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="scheduled"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.ForeignKeyConstraint(
            ["gym_id", "trainer_gym_user_id"],
            ["gym_users.gym_id", "gym_users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("ends_at > starts_at", name="times"),
        sa.CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled', 'no_show')", name="status"
        ),
    )
    op.create_index("ix_trainer_sessions_gym_id", "trainer_sessions", ["gym_id"])
    op.create_index(
        "ix_trainer_sessions_trainer_time",
        "trainer_sessions",
        ["gym_id", "trainer_gym_user_id", "starts_at"],
    )
    op.create_index(
        "ix_trainer_sessions_member", "trainer_sessions", ["gym_id", "member_id", "starts_at"]
    )

    for table in TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    op.execute("ALTER TABLE member_notes DROP CONSTRAINT ck_member_notes_visibility")
    op.drop_column("member_notes", "visibility")
