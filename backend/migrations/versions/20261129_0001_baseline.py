"""Baseline: extensions, tenant-context function, runtime role grants.

Roles themselves are created by infra/postgres/init/01-roles.sh (needs CREATEROLE). This
migration runs as the schema owner and grants the runtime roles access to every table the
owner creates from now on (ALTER DEFAULT PRIVILEGES), so later migrations need no grants.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _roles() -> str:
    s = get_settings()
    return f'"{s.db_app_role}", "{s.db_platform_role}"'


def upgrade() -> None:
    roles = _roles()
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # NULL when no tenant is bound → tenant policies match nothing (fail-closed).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_gym_id() RETURNS uuid
        LANGUAGE sql STABLE PARALLEL SAFE AS
        $$ SELECT NULLIF(current_setting('app.gym_id', true), '')::uuid $$
        """
    )

    op.execute(f"GRANT USAGE ON SCHEMA public TO {roles}")
    op.execute(f"GRANT EXECUTE ON FUNCTION app_current_gym_id() TO {roles}")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {roles}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {roles}"
    )
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO {roles}")


def downgrade() -> None:
    roles = _roles()
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM {roles}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {roles}"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {roles}"
    )
    op.execute("DROP FUNCTION IF EXISTS app_current_gym_id()")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {roles}")
    # Extensions are left in place: dropping them could break objects created outside Alembic.
