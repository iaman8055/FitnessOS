"""Phase 15: notification channels. Per-user channel preferences, the delivery outbox (email,
WhatsApp, Web Push) with retry state, Web Push device subscriptions, and gym message-template
overrides. ``notices.notified_at`` / ``lead_followups.notified_at`` mark rows the scheduler has
announced (ADR-039).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = (
    "notification_preferences",
    "notification_deliveries",
    "push_subscriptions",
    "message_templates",
)
EXTERNAL = "'email', 'whatsapp', 'push'"


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _ts() -> list[sa.Column]:
    return [_created(), sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False)]


def _user_id() -> sa.Column:
    return sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.add_column("notices", sa.Column("notified_at", TS))
    op.add_column("lead_followups", sa.Column("notified_at", TS))

    op.create_table(
        "notification_preferences",
        *_base(),
        _user_id(),
        sa.Column("type", sa.String(48), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        *_ts(),
        sa.UniqueConstraint("gym_id", "user_id", "type", "channel"),
        sa.CheckConstraint(f"channel IN ({EXTERNAL})", name="channel"),
    )

    op.create_table(
        "notification_deliveries",
        *_base(),
        sa.Column(
            "notification_id",
            UUID,
            sa.ForeignKey("notifications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_attempt_at", TS, nullable=False),
        sa.Column("claimed_at", TS),
        sa.Column("provider_ref", sa.String(128)),
        sa.Column("recipient", sa.String(64)),
        sa.Column("last_error", sa.String(300)),
        sa.Column("sent_at", TS),
        *_ts(),
        sa.UniqueConstraint("gym_id", "notification_id", "channel"),
        sa.CheckConstraint(f"channel IN ({EXTERNAL})", name="channel"),
        sa.CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'delivered', 'read', 'failed', 'skipped')",
            name="status",
        ),
    )
    op.create_index(
        "ix_notification_deliveries_due",
        "notification_deliveries",
        ["gym_id", "next_attempt_at"],
        postgresql_where=sa.text("status = 'queued'"),
    )
    op.create_index(
        "ix_notification_deliveries_ref", "notification_deliveries", ["gym_id", "provider_ref"]
    )
    op.create_index(
        "ix_notification_deliveries_recent", "notification_deliveries", ["gym_id", "created_at"]
    )

    op.create_table(
        "push_subscriptions",
        *_base(),
        _user_id(),
        sa.Column("endpoint", sa.Text, nullable=False),
        sa.Column("endpoint_hash", sa.String(64), nullable=False),
        sa.Column("p256dh", sa.String(200), nullable=False),
        sa.Column("auth", sa.String(100), nullable=False),
        sa.Column("user_agent", sa.String(200)),
        sa.Column("last_success_at", TS),
        sa.Column("failure_count", sa.Integer, nullable=False, server_default="0"),
        _created(),
        sa.UniqueConstraint("gym_id", "endpoint_hash"),
    )
    op.create_index("ix_push_subscriptions_user", "push_subscriptions", ["gym_id", "user_id"])

    op.create_table(
        "message_templates",
        *_base(),
        sa.Column("type", sa.String(48), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("subject", sa.String(160)),
        sa.Column("body", sa.Text),
        sa.Column("wa_template_name", sa.String(512)),
        sa.Column("wa_language", sa.String(15)),
        sa.Column("wa_params", pg.JSONB),
        sa.Column("updated_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.UniqueConstraint("gym_id", "type", "channel"),
        sa.CheckConstraint("channel IN ('in_app', 'email', 'whatsapp', 'push')", name="channel"),
    )

    for table in TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    op.drop_column("lead_followups", "notified_at")
    op.drop_column("notices", "notified_at")
