"""Phase 4: features catalog, SaaS plans/prices/features, gym subscriptions + events,
entitlement overrides, platform invoices + payments.

These are platform tables (no tenant RLS); gym-facing endpoints filter by the token's gym.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.core.config import get_settings

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "features",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("unit", sa.String(32)),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("kind IN ('boolean', 'limit')", name="kind"),
    )

    op.create_table(
        "saas_plans",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("trial_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        *_ts(),
        sa.CheckConstraint("status IN ('draft', 'active', 'retired')", name="status"),
        sa.CheckConstraint("trial_days BETWEEN 0 AND 90", name="trial_days"),
        sa.CheckConstraint("code ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="code_format"),
    )

    op.create_table(
        "saas_plan_prices",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "plan_id", UUID, sa.ForeignKey("saas_plans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("billing_interval", sa.String(16), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _created(),
        sa.CheckConstraint("billing_interval IN ('month', 'quarter', 'year')", name="interval"),
        sa.CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
    )
    op.create_index(
        "uq_saas_plan_prices_active",
        "saas_plan_prices",
        ["plan_id", "billing_interval", "currency"],
        unique=True,
        postgresql_where=sa.text("active"),
    )

    op.create_table(
        "saas_plan_features",
        sa.Column(
            "plan_id", UUID, sa.ForeignKey("saas_plans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "feature_key",
            sa.String(64),
            sa.ForeignKey("features.key", ondelete="CASCADE", onupdate="CASCADE"),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("limit_value", sa.Integer()),
        sa.PrimaryKeyConstraint("plan_id", "feature_key"),
        sa.CheckConstraint("limit_value IS NULL OR limit_value >= 0", name="limit_non_negative"),
    )

    op.create_table(
        "gym_subscriptions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "plan_id", UUID, sa.ForeignKey("saas_plans.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("price_id", UUID, sa.ForeignKey("saas_plan_prices.id", ondelete="RESTRICT")),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("trial_ends_at", TS),
        sa.Column("current_period_start", TS),
        sa.Column("current_period_end", TS),
        sa.Column("past_due_since", TS),
        sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ended_at", TS),
        sa.Column("provider_ref", sa.String(128)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'cancelled', 'expired')", name="status"
        ),
    )
    op.create_index("ix_gym_subscriptions_gym_id", "gym_subscriptions", ["gym_id"])
    op.create_index(
        "uq_gym_subscriptions_open",
        "gym_subscriptions",
        ["gym_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('trialing', 'active', 'past_due')"),
    )

    op.create_table(
        "gym_subscription_events",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "subscription_id", UUID, sa.ForeignKey("gym_subscriptions.id", ondelete="SET NULL")
        ),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("from_status", sa.String(16)),
        sa.Column("to_status", sa.String(16)),
        sa.Column("data", pg.JSONB()),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        _created(),
    )
    op.create_index("ix_gym_subscription_events_gym_id", "gym_subscription_events", ["gym_id"])

    op.create_table(
        "gym_entitlement_overrides",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "feature_key",
            sa.String(64),
            sa.ForeignKey("features.key", ondelete="CASCADE", onupdate="CASCADE"),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean()),
        sa.Column("limit_value", sa.Integer()),
        sa.Column("unlimited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("expires_at", TS),
        sa.Column("revoked_at", TS),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        _created(),
        sa.CheckConstraint(
            "enabled IS NOT NULL OR limit_value IS NOT NULL OR unlimited", name="has_effect"
        ),
        sa.CheckConstraint("limit_value IS NULL OR limit_value >= 0", name="limit_non_negative"),
    )
    op.create_index("ix_gym_entitlement_overrides_gym_id", "gym_entitlement_overrides", ["gym_id"])
    op.create_index(
        "uq_gym_entitlement_overrides_active",
        "gym_entitlement_overrides",
        ["gym_id", "feature_key"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.execute("CREATE SEQUENCE platform_invoice_number_seq START 1")
    s = get_settings()
    op.execute(
        f'GRANT USAGE, SELECT ON SEQUENCE platform_invoice_number_seq TO "{s.db_app_role}", '
        f'"{s.db_platform_role}"'
    )

    op.create_table(
        "platform_invoices",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("number", sa.String(32), nullable=False, unique=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "subscription_id", UUID, sa.ForeignKey("gym_subscriptions.id", ondelete="SET NULL")
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("subtotal_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_label", sa.String(16)),
        sa.Column("tax_rate_bp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tax_minor", sa.BigInteger(), nullable=False),
        sa.Column("total_minor", sa.BigInteger(), nullable=False),
        sa.Column("line_items", pg.JSONB(), nullable=False),
        sa.Column("bill_to", pg.JSONB(), nullable=False),
        sa.Column("period_start", sa.Date()),
        sa.Column("period_end", sa.Date()),
        sa.Column("issued_at", TS, nullable=False),
        sa.Column("due_at", TS, nullable=False),
        sa.Column("paid_at", TS),
        sa.Column("voided_at", TS),
        sa.Column("void_reason", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.CheckConstraint("status IN ('issued', 'paid', 'void')", name="status"),
        sa.CheckConstraint(
            "total_minor = subtotal_minor + tax_minor AND subtotal_minor >= 0 AND tax_minor >= 0",
            name="totals",
        ),
    )
    op.create_index(
        "ix_platform_invoices_gym_id_issued_at", "platform_invoices", ["gym_id", "issued_at"]
    )
    op.create_index("ix_platform_invoices_status_due_at", "platform_invoices", ["status", "due_at"])

    op.create_table(
        "platform_payments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "invoice_id",
            UUID,
            sa.ForeignKey("platform_invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("reference", sa.String(128)),
        sa.Column("received_at", TS, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="recorded"),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        _created(),
        sa.CheckConstraint("amount_minor > 0", name="amount_positive"),
        sa.CheckConstraint(
            "method IN ('bank_transfer', 'upi', 'card', 'cash', 'cheque', 'other')", name="method"
        ),
        sa.CheckConstraint("status IN ('recorded', 'void')", name="status"),
    )
    op.create_index("ix_platform_payments_invoice_id", "platform_payments", ["invoice_id"])
    # Money rows are never deleted (DATABASE_DESIGN §1).
    roles = f'"{s.db_app_role}", "{s.db_platform_role}"'
    op.execute(f"REVOKE DELETE, TRUNCATE ON platform_invoices, platform_payments FROM {roles}")


def downgrade() -> None:
    for table in (
        "platform_payments",
        "platform_invoices",
        "gym_entitlement_overrides",
        "gym_subscription_events",
        "gym_subscriptions",
        "saas_plan_features",
        "saas_plan_prices",
        "saas_plans",
        "features",
    ):
        op.drop_table(table)
    op.execute("DROP SEQUENCE IF EXISTS platform_invoice_number_seq")
