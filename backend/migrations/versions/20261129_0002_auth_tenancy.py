"""Phase 2: identity, tenancy, RBAC, sessions, invitations, audit log.

RLS:
- gym_users, roles, role_permissions, gym_user_roles, invitations: tenant_isolation (FORCE).
- gym_users additionally: self_membership_read — a user-scoped auth transaction
  (app.user_id set, no gym) can SELECT that user's own memberships across gyms.
- audit_logs: reads see the bound gym only; inserts must target the bound gym or NULL
  (platform-level events). UPDATE/DELETE revoked from the runtime roles (append-only).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.core.config import get_settings
from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TENANT_TABLES = ("gym_users", "roles", "role_permissions", "gym_user_roles", "invitations")

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _roles() -> str:
    s = get_settings()
    return f'"{s.db_app_role}", "{s.db_platform_role}"'


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_user_id() RETURNS uuid
        LANGUAGE sql STABLE PARALLEL SAFE AS
        $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION app_current_user_id() TO {_roles()}")

    op.create_table(
        "users",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("email", pg.CITEXT(), nullable=True),
        sa.Column("phone", sa.String(16), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("is_platform_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("email_verified_at", TS),
        sa.Column("last_login_at", TS),
        sa.Column("password_changed_at", TS),
        *_ts(),
        sa.CheckConstraint("email IS NOT NULL OR phone IS NOT NULL", name="email_or_phone"),
        sa.CheckConstraint(r"phone ~ '^\+[1-9][0-9]{7,14}$'", name="phone_e164"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="status"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("phone"),
    )

    op.create_table(
        "gyms",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(63), nullable=False),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("timezone", sa.String(64), server_default="Asia/Kolkata", nullable=False),
        *_ts(),
        sa.CheckConstraint(
            "status IN ('trial', 'active', 'past_due', 'suspended', 'expired', 'closed')",
            name="status",
        ),
        sa.CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),
        sa.UniqueConstraint("slug"),
    )

    op.create_table(
        "gym_users",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("branch_scope", pg.ARRAY(UUID)),
        sa.Column("last_login_at", TS),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_ts(),
        sa.UniqueConstraint("gym_id", "user_id"),
        sa.UniqueConstraint("gym_id", "id"),
        sa.CheckConstraint("kind IN ('owner', 'staff', 'trainer', 'member')", name="kind"),
        sa.CheckConstraint("status IN ('invited', 'active', 'disabled')", name="status"),
    )
    op.create_index("ix_gym_users_gym_id", "gym_users", ["gym_id"])
    op.create_index("ix_gym_users_user_id", "gym_users", ["user_id"])

    op.create_table(
        "permission_catalog",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("module", sa.String(32), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "roles",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.String(255)),
        sa.Column("is_system", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("template_key", sa.String(32)),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
    )
    op.create_index("ix_roles_gym_id", "roles", ["gym_id"])
    op.create_index(
        "uq_roles_gym_id_template_key",
        "roles",
        ["gym_id", "template_key"],
        unique=True,
        postgresql_where=sa.text("template_key IS NOT NULL"),
    )
    op.execute("CREATE UNIQUE INDEX uq_roles_gym_id_lower_name ON roles (gym_id, lower(name))")

    op.create_table(
        "role_permissions",
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("role_id", UUID, nullable=False),
        sa.Column(
            "permission_key",
            sa.String(64),
            sa.ForeignKey("permission_catalog.key", ondelete="CASCADE", onupdate="CASCADE"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_key"),
        sa.ForeignKeyConstraint(
            ["gym_id", "role_id"], ["roles.gym_id", "roles.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_role_permissions_gym_id", "role_permissions", ["gym_id"])

    op.create_table(
        "gym_user_roles",
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("gym_user_id", UUID, nullable=False),
        sa.Column("role_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("gym_user_id", "role_id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "role_id"], ["roles.gym_id", "roles.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_gym_user_roles_gym_id", "gym_user_roles", ["gym_id"])
    op.create_index("ix_gym_user_roles_role_id", "gym_user_roles", ["role_id"])

    op.create_table(
        "auth_sessions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="CASCADE")),
        sa.Column("gym_user_id", UUID),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("last_used_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("revoked_at", TS),
        sa.Column("revoke_reason", sa.String(32)),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(256)),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("scope IN ('platform', 'tenant', 'user')", name="scope"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "session_id",
            UUID,
            sa.ForeignKey("auth_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("rotated_at", TS),
        sa.Column("replaced_by_id", UUID),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"])

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("used_at", TS),
        sa.Column("requested_ip", sa.String(64)),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])

    op.create_table(
        "invitations",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("role_id", UUID, nullable=False),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("invited_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("accepted_at", TS),
        sa.Column("accepted_user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("revoked_at", TS),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("token_hash"),
        sa.ForeignKeyConstraint(
            ["gym_id", "role_id"], ["roles.gym_id", "roles.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="status"),
        sa.CheckConstraint("kind IN ('owner', 'staff', 'trainer', 'member')", name="kind"),
    )
    op.create_index("ix_invitations_gym_id", "invitations", ["gym_id"])
    op.create_index(
        "uq_invitations_gym_id_email_pending",
        "invitations",
        ["gym_id", "email"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT")),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(32)),
        sa.Column("entity_id", UUID),
        sa.Column("changes", pg.JSONB()),
        sa.Column("ip", sa.String(64)),
        sa.Column("request_id", sa.String(128)),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.execute(
        "CREATE INDEX ix_audit_logs_gym_id_created_at ON audit_logs (gym_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_audit_logs_actor_user_id_created_at "
        "ON audit_logs (actor_user_id, created_at DESC)"
    )

    # --- Row-Level Security -------------------------------------------------------------
    for table in TENANT_TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)
    op.execute(
        "CREATE POLICY self_membership_read ON gym_users FOR SELECT "
        "USING (user_id = app_current_user_id())"
    )

    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY audit_read ON audit_logs FOR SELECT USING (gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY audit_insert ON audit_logs FOR INSERT "
        "WITH CHECK (gym_id IS NULL OR gym_id = app_current_gym_id())"
    )
    # Append-only for runtime roles (default privileges granted UPDATE/DELETE in 0001).
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM {_roles()}")


def downgrade() -> None:
    op.drop_table("audit_logs")
    for table in reversed(TENANT_TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
    op.execute("DROP POLICY IF EXISTS self_membership_read ON gym_users")
    for table in (
        "invitations",
        "password_reset_tokens",
        "refresh_tokens",
        "auth_sessions",
        "gym_user_roles",
        "role_permissions",
        "roles",
        "permission_catalog",
        "gym_users",
        "gyms",
        "users",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS app_current_user_id()")
