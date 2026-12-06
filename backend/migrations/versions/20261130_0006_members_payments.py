"""Phase 6: members, notes, membership plans/terms/freezes/history, reminder rules, payments,
allocations, per-gym sequences, in-app notifications. All tenant tables (RLS FORCE).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.core.config import get_settings
from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = (
    "members",
    "member_notes",
    "membership_plans",
    "member_subscriptions",
    "membership_freezes",
    "membership_status_history",
    "reminder_rules",
    "payments",
    "payment_allocations",
    "gym_sequences",
    "notifications",
)


def _gym() -> sa.Column:
    return sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _users(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))


def upgrade() -> None:
    op.add_column("invitations", sa.Column("member_id", UUID))

    op.create_table(
        "members",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("gym_user_id", UUID),
        sa.Column("member_code", sa.String(32), nullable=False),
        sa.Column("home_branch_id", UUID),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80)),
        sa.Column("phone", sa.String(16)),
        sa.Column("email", pg.CITEXT()),
        sa.Column("date_of_birth", sa.Date()),
        sa.Column("sex", sa.String(8)),
        sa.Column("emergency_contact", pg.JSONB()),
        sa.Column("joined_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="none"),
        _users("created_by"),
        *_ts(),
        sa.Column("deleted_at", TS),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "home_branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("sex IS NULL OR sex IN ('female', 'male', 'other')", name="sex"),
        sa.CheckConstraint(r"phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$'", name="phone_e164"),
        sa.CheckConstraint(
            "status IN ('none', 'scheduled', 'active', 'frozen', 'grace', 'expired')", name="status"
        ),
    )
    op.create_index("ix_members_gym_id", "members", ["gym_id"])
    op.create_index("ix_members_gym_id_status", "members", ["gym_id", "status"])
    op.create_index(
        "uq_members_gym_id_member_code",
        "members",
        ["gym_id", "member_code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_members_gym_user_id",
        "members",
        ["gym_user_id"],
        unique=True,
        postgresql_where=sa.text("gym_user_id IS NOT NULL"),
    )
    op.execute("CREATE INDEX ix_members_phone ON members (gym_id, phone) WHERE deleted_at IS NULL")
    op.execute(
        "CREATE INDEX ix_members_name_trgm ON members USING gin "
        "(lower(first_name || ' ' || coalesce(last_name, '')) gin_trgm_ops)"
    )
    op.create_foreign_key(
        "fk_invitations_gym_id_member_id_members",
        "invitations",
        "members",
        ["gym_id", "member_id"],
        ["gym_id", "id"],
        ondelete="RESTRICT",
    )

    op.create_table(
        "member_notes",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("member_id", UUID, nullable=False),
        _users("author_id"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("deleted_at", TS),
        _created(),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_member_notes_gym_id", "member_notes", ["gym_id"])
    op.create_index("ix_member_notes_member_id", "member_notes", ["member_id"])

    op.create_table(
        "membership_plans",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("duration_value", sa.Integer(), nullable=False),
        sa.Column("duration_unit", sa.String(8), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("registration_fee_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("freeze_max_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("freeze_max_times", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("grace_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("includes_pt", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pt_sessions", sa.Integer()),
        sa.Column("branch_ids", pg.ARRAY(UUID)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.CheckConstraint("duration_value > 0", name="duration_positive"),
        sa.CheckConstraint("duration_unit IN ('day', 'month')", name="duration_unit"),
        sa.CheckConstraint("price_minor >= 0 AND registration_fee_minor >= 0", name="money"),
        sa.CheckConstraint("freeze_max_days >= 0 AND freeze_max_times >= 0", name="freeze"),
        sa.CheckConstraint("grace_days BETWEEN 0 AND 60", name="grace"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="status"),
    )
    op.create_index("ix_membership_plans_gym_id", "membership_plans", ["gym_id"])

    op.create_table(
        "member_subscriptions",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("plan_id", UUID, nullable=False),
        sa.Column("plan_name", sa.String(80), nullable=False),
        sa.Column("duration_value", sa.Integer(), nullable=False),
        sa.Column("duration_unit", sa.String(8), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("registration_fee_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("freeze_max_days", sa.Integer(), nullable=False),
        sa.Column("freeze_max_times", sa.Integer(), nullable=False),
        sa.Column("grace_days", sa.Integer(), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("discount_reason", sa.String(200)),
        sa.Column("amount_due_minor", sa.BigInteger(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("freeze_days_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("freezes_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("renewed_from_id", UUID),
        sa.Column("cancelled_at", TS),
        sa.Column("cancel_reason", sa.Text()),
        _users("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["membership_plans.gym_id", "membership_plans.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("end_date >= start_date", name="dates"),
        sa.CheckConstraint("amount_due_minor >= 0 AND discount_minor >= 0", name="money"),
        sa.CheckConstraint(
            "status IN ('scheduled', 'active', 'frozen', 'grace', 'expired', 'cancelled')",
            name="status",
        ),
    )
    op.create_index("ix_member_subscriptions_gym_id", "member_subscriptions", ["gym_id"])
    op.create_index(
        "ix_member_subscriptions_member_id", "member_subscriptions", ["gym_id", "member_id"]
    )
    op.create_index(
        "ix_member_subscriptions_end_date", "member_subscriptions", ["gym_id", "end_date"]
    )
    op.execute(
        "CREATE INDEX ix_member_subscriptions_live ON member_subscriptions (gym_id, end_date) "
        "WHERE status IN ('active', 'frozen', 'grace')"
    )

    op.create_table(
        "membership_freezes",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(200)),
        sa.Column("ended_early_on", sa.Date()),
        _users("created_by"),
        _created(),
        sa.ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("end_date >= start_date", name="dates"),
    )
    op.create_index("ix_membership_freezes_gym_id", "membership_freezes", ["gym_id"])
    op.create_index(
        "ix_membership_freezes_subscription_id", "membership_freezes", ["subscription_id"]
    )

    op.create_table(
        "membership_status_history",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("from_status", sa.String(16)),
        sa.Column("to_status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(200)),
        _users("actor_user_id"),
        _created(),
        sa.ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_membership_status_history_gym_id", "membership_status_history", ["gym_id"])
    op.create_index(
        "ix_membership_status_history_subscription_id",
        "membership_status_history",
        ["subscription_id"],
    )

    op.create_table(
        "reminder_rules",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("offset_days", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.UniqueConstraint("gym_id", "offset_days"),
        sa.CheckConstraint("offset_days BETWEEN -60 AND 60", name="offset"),
    )
    op.create_index("ix_reminder_rules_gym_id", "reminder_rules", ["gym_id"])

    op.create_table(
        "payments",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("paid_at", TS, nullable=False),
        sa.Column("reference", sa.String(128)),
        sa.Column("notes", sa.Text()),
        sa.Column("receipt_no", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="recorded"),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("branch_id", UUID),
        _users("recorded_by"),
        sa.Column("voided_at", TS),
        sa.Column("void_reason", sa.Text()),
        _users("voided_by"),
        _created(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("gym_id", "receipt_no"),
        sa.UniqueConstraint("gym_id", "idempotency_key"),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("amount_minor > 0", name="amount_positive"),
        sa.CheckConstraint(
            "method IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')", name="method"
        ),
        sa.CheckConstraint("status IN ('recorded', 'void')", name="status"),
    )
    op.create_index("ix_payments_gym_id", "payments", ["gym_id"])
    op.create_index("ix_payments_gym_id_paid_at", "payments", ["gym_id", "paid_at"])
    op.create_index("ix_payments_member_id", "payments", ["gym_id", "member_id"])

    op.create_table(
        "payment_allocations",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("payment_id", UUID, nullable=False),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["gym_id", "payment_id"], ["payments.gym_id", "payments.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("amount_minor > 0", name="amount_positive"),
    )
    op.create_index("ix_payment_allocations_gym_id", "payment_allocations", ["gym_id"])
    op.create_index("ix_payment_allocations_payment_id", "payment_allocations", ["payment_id"])
    op.create_index(
        "ix_payment_allocations_subscription_id", "payment_allocations", ["subscription_id"]
    )

    op.create_table(
        "gym_sequences",
        _gym(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("next_value", sa.BigInteger(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("gym_id", "name"),
    )

    op.create_table(
        "notifications",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(48), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("data", pg.JSONB()),
        sa.Column("dedupe_key", sa.String(160)),
        sa.Column("read_at", TS),
        _created(),
        sa.UniqueConstraint("gym_id", "dedupe_key"),
    )
    op.create_index("ix_notifications_gym_id", "notifications", ["gym_id"])
    op.create_index(
        "ix_notifications_user_unread",
        "notifications",
        ["gym_id", "user_id", "created_at"],
        postgresql_where=sa.text("read_at IS NULL"),
    )

    for table in TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)
    s = get_settings()
    roles = f'"{s.db_app_role}", "{s.db_platform_role}"'
    # Money rows are voided, never deleted (DATABASE_DESIGN §1).
    op.execute(f"REVOKE DELETE, TRUNCATE ON payments, payment_allocations FROM {roles}")


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
    op.drop_constraint("fk_invitations_gym_id_member_id_members", "invitations", type_="foreignkey")
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_column("invitations", "member_id")
