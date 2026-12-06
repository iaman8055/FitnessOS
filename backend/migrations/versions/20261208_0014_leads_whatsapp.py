"""Phase 14: enquiry CRM (leads, follow-ups, activity timeline) and WhatsApp Cloud API
(account per gym, synced templates, conversations, messages). Tenant tables get RLS; webhook
routing reuses the global ``integration_credentials`` table with a new kind (ADR-038).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = (
    "leads",
    "lead_followups",
    "lead_activities",
    "whatsapp_accounts",
    "whatsapp_templates",
    "whatsapp_conversations",
    "whatsapp_messages",
)
STATUSES = "'new', 'contacted', 'visit_scheduled', 'interested', 'follow_up', 'converted', 'lost'"
SOURCES = "'walk_in', 'phone_call', 'whatsapp', 'website', 'referral', 'social_media', 'other'"
CHANNELS = "'call', 'whatsapp', 'visit', 'sms', 'email', 'other'"


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _ts() -> list[sa.Column]:
    return [_created(), sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False)]


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))


def _fk(cols: list[str], target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["gym_id", *cols], [f"{target}.gym_id", f"{target}.id"], ondelete="RESTRICT"
    )


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_integration_credentials_kind"), "integration_credentials", type_="check"
    )
    op.create_check_constraint(
        "kind", "integration_credentials", "kind IN ('agent', 'adms_serial', 'whatsapp_phone')"
    )

    op.create_table(
        "leads",
        *_base(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(20)),
        sa.Column("email", sa.String(254)),
        sa.Column("source", sa.String(16), nullable=False, server_default="walk_in"),
        sa.Column("interest", sa.String(200)),
        sa.Column("preferred_duration", sa.String(40)),
        sa.Column("interested_plan_id", UUID),
        sa.Column("branch_id", UUID),
        sa.Column("assigned_to", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column("lost_reason", sa.String(200)),
        sa.Column("next_followup_at", TS),
        sa.Column("last_contacted_at", TS),
        sa.Column("visit_at", TS),
        sa.Column("converted_member_id", UUID),
        sa.Column("converted_at", TS),
        sa.Column("whatsapp_opt_in_at", TS),
        sa.Column("whatsapp_opt_out_at", TS),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _fk(["branch_id"], "branches"),
        _fk(["assigned_to"], "gym_users"),
        _fk(["converted_member_id"], "members"),
        _fk(["interested_plan_id"], "membership_plans"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="status"),
        sa.CheckConstraint(f"source IN ({SOURCES})", name="source"),
        sa.CheckConstraint(
            "(status = 'converted') = (converted_member_id IS NOT NULL)", name="converted"
        ),
    )
    op.create_index("ix_leads_pipeline", "leads", ["gym_id", "status", "next_followup_at"])
    op.create_index("ix_leads_phone", "leads", ["gym_id", "phone"])
    op.create_index("ix_leads_assigned", "leads", ["gym_id", "assigned_to"])

    op.create_table(
        "lead_followups",
        *_base(),
        sa.Column("lead_id", UUID, nullable=False),
        sa.Column("due_at", TS, nullable=False),
        sa.Column("channel", sa.String(16), nullable=False, server_default="call"),
        sa.Column("note", sa.String(500)),
        sa.Column("assigned_to", UUID),
        sa.Column("done_at", TS),
        sa.Column("outcome", sa.String(500)),
        _user("done_by"),
        sa.Column("cancelled_at", TS),
        _user("created_by"),
        _created(),
        sa.UniqueConstraint("gym_id", "id"),
        _fk(["lead_id"], "leads"),
        _fk(["assigned_to"], "gym_users"),
        sa.CheckConstraint(f"channel IN ({CHANNELS})", name="channel"),
    )
    op.create_index(
        "ix_lead_followups_open",
        "lead_followups",
        ["gym_id", "due_at"],
        postgresql_where=sa.text("done_at IS NULL AND cancelled_at IS NULL"),
    )
    op.create_index("ix_lead_followups_lead", "lead_followups", ["gym_id", "lead_id"])

    op.create_table(
        "lead_activities",
        *_base(),
        sa.Column("lead_id", UUID, nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("body", sa.String(1000)),
        sa.Column("data", pg.JSONB()),
        _user("actor_user_id"),
        _created(),
        _fk(["lead_id"], "leads"),
    )
    op.create_index(
        "ix_lead_activities_lead", "lead_activities", ["gym_id", "lead_id", "created_at"]
    )

    op.create_table(
        "whatsapp_accounts",
        *_base(),
        sa.Column("waba_id", sa.String(32), nullable=False),
        sa.Column("phone_number_id", sa.String(32), nullable=False),
        sa.Column("display_phone", sa.String(32)),
        sa.Column("verified_name", sa.String(120)),
        sa.Column("access_token_enc", sa.Text()),
        sa.Column("token_hint", sa.String(8)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("last_error", sa.String(300)),
        sa.Column("templates_synced_at", TS),
        _user("connected_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id"),
        sa.CheckConstraint("status IN ('active', 'error', 'disconnected')", name="status"),
    )
    op.create_index(
        "ix_whatsapp_accounts_phone_number_id", "whatsapp_accounts", ["phone_number_id"]
    )
    op.create_table(
        "whatsapp_templates",
        *_base(),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("language", sa.String(15), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("param_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("components", pg.JSONB()),
        sa.Column("synced_at", TS, nullable=False),
        *_ts(),
        sa.UniqueConstraint("gym_id", "name", "language"),
    )
    op.create_table(
        "whatsapp_conversations",
        *_base(),
        sa.Column("contact_phone", sa.String(20), nullable=False),
        sa.Column("contact_name", sa.String(120)),
        sa.Column("lead_id", UUID),
        sa.Column("member_id", UUID),
        sa.Column("last_inbound_at", TS),
        sa.Column("last_message_at", TS),
        sa.Column("last_message_preview", sa.String(120)),
        sa.Column("unread_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("opted_out_at", TS),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("gym_id", "contact_phone"),
        _fk(["lead_id"], "leads"),
        _fk(["member_id"], "members"),
    )
    op.create_index(
        "ix_whatsapp_conversations_recent",
        "whatsapp_conversations",
        ["gym_id", "last_message_at"],
    )
    op.create_table(
        "whatsapp_messages",
        *_base(),
        sa.Column("conversation_id", UUID, nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("wamid", sa.String(128)),
        sa.Column("type", sa.String(16), nullable=False, server_default="text"),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("template_name", sa.String(512)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(300)),
        _user("sent_by"),
        sa.Column("sent_at", TS),
        sa.Column("status_at", TS),
        _created(),
        _fk(["conversation_id"], "whatsapp_conversations"),
        sa.CheckConstraint("direction IN ('in', 'out')", name="direction"),
        sa.CheckConstraint(
            "status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed')",
            name="status",
        ),
    )
    op.create_index(
        "uq_whatsapp_messages_wamid",
        "whatsapp_messages",
        ["gym_id", "wamid"],
        unique=True,
        postgresql_where=sa.text("wamid IS NOT NULL"),
    )
    op.create_index(
        "ix_whatsapp_messages_conversation",
        "whatsapp_messages",
        ["gym_id", "conversation_id", "created_at"],
    )

    for table in TABLES:
        op.create_index(f"ix_{table}_gym_id", table, ["gym_id"])
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    op.execute("DELETE FROM integration_credentials WHERE kind = 'whatsapp_phone'")
    op.drop_constraint(
        op.f("ck_integration_credentials_kind"), "integration_credentials", type_="check"
    )
    op.create_check_constraint(
        "kind", "integration_credentials", "kind IN ('agent', 'adms_serial')"
    )
