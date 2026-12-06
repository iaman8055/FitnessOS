"""PostgreSQL Row-Level Security helpers (docs/DATABASE_DESIGN.md §2).

The runtime role has no BYPASSRLS; each transaction sets ``app.gym_id`` with SET LOCAL semantics.
When it is unset, ``app_current_gym_id()`` returns NULL and tenant policies match no rows.

``app.user_id`` is set ONLY in user-scoped auth transactions that have no gym bound (listing a
user's own memberships at login / switch-tenant). Tenant transactions never set it, so the
self-membership policy on ``gym_users`` can't widen what a tenant request sees.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

GYM_SETTING = "app.gym_id"
USER_SETTING = "app.user_id"
POLICY_NAME = "tenant_isolation"


def enable_tenant_rls_sql(table: str, column: str = "gym_id") -> list[str]:
    """SQL statements that put a table under tenant isolation. Used from Alembic migrations."""
    return [
        f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY',
        f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY',
        (
            f'CREATE POLICY {POLICY_NAME} ON "{table}" '
            f"USING ({column} = app_current_gym_id()) "
            f"WITH CHECK ({column} = app_current_gym_id())"
        ),
    ]


def disable_tenant_rls_sql(table: str) -> list[str]:
    return [
        f'DROP POLICY IF EXISTS {POLICY_NAME} ON "{table}"',
        f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY',
        f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY',
    ]


async def _set(conn: AsyncSession | AsyncConnection, key: str, value: uuid.UUID) -> None:
    await conn.execute(
        text("SELECT set_config(:key, :value, true)"), {"key": key, "value": str(value)}
    )


async def set_tenant(conn: AsyncSession | AsyncConnection, gym_id: uuid.UUID) -> None:
    """Bind the current *transaction* to a gym (equivalent to SET LOCAL)."""
    await _set(conn, GYM_SETTING, gym_id)


async def set_user(conn: AsyncSession | AsyncConnection, user_id: uuid.UUID) -> None:
    """Bind the current transaction to a user for the self-membership read policy."""
    await _set(conn, USER_SETTING, user_id)
