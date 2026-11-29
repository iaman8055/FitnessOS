"""Integration tests against the real Compose stack.

Run:  scripts/dev.ps1 test-integration   (or ./scripts/dev.sh test-integration)
They need DATABASE_URL (app role), DATABASE_MIGRATION_URL (owner role), REDIS_URL and S3_* in the
environment, with migrations applied and a worker running.
"""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.database.rls import enable_tenant_rls_sql
from app.database.session import Database
from app.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("FOS_INTEGRATION") != "1", reason="set FOS_INTEGRATION=1 to run"
    ),
]

TABLE = "_rls_probe"


def test_ready_all_dependencies_ok() -> None:
    with TestClient(create_app()) as client:
        r = client.get("/api/v1/health/ready")
    body = r.json()
    assert r.status_code == 200, body
    for name in ("database", "redis", "storage"):
        assert body["checks"][name]["status"] == "ok"


async def test_runtime_role_cannot_bypass_rls() -> None:
    db = Database(get_settings())
    async with db.engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one()
    await db.dispose()
    assert row == (False, False)


@pytest.fixture
async def owner_engine() -> AsyncIterator[AsyncEngine]:
    url = get_settings().database_migration_url
    assert url is not None, "DATABASE_MIGRATION_URL required"
    engine = create_async_engine(url.get_secret_value())
    async with engine.begin() as conn:
        await conn.execute(text(f'DROP TABLE IF EXISTS "{TABLE}"'))
        await conn.execute(text(f'CREATE TABLE "{TABLE}" (gym_id uuid NOT NULL, label text)'))
        for stmt in enable_tenant_rls_sql(TABLE):
            await conn.execute(text(stmt))
    yield engine
    async with engine.begin() as conn:
        await conn.execute(text(f'DROP TABLE IF EXISTS "{TABLE}"'))
    await engine.dispose()


async def test_rls_isolates_tenants_and_fails_closed(owner_engine: AsyncEngine) -> None:
    gym_a, gym_b = uuid.uuid4(), uuid.uuid4()
    db = Database(get_settings())  # runtime role; table privileges come from default grants
    try:
        async with db.tenant_transaction(gym_a) as s:
            await s.execute(text(f"INSERT INTO {TABLE} VALUES (:g, 'a1')"), {"g": gym_a})
        async with db.tenant_transaction(gym_b) as s:
            await s.execute(text(f"INSERT INTO {TABLE} VALUES (:g, 'b1')"), {"g": gym_b})

        async with db.tenant_transaction(gym_a) as s:
            labels = (await s.execute(text(f"SELECT label FROM {TABLE}"))).scalars().all()
        assert labels == ["a1"]

        # No tenant bound → zero rows, even though two rows exist.
        async with db.session() as s:
            count = (await s.execute(text(f"SELECT count(*) FROM {TABLE}"))).scalar_one()
        assert count == 0

        # Writing another gym's row while bound to gym A is rejected by WITH CHECK.
        with pytest.raises(DBAPIError, match="row-level security"):
            async with db.tenant_transaction(gym_a) as s:
                await s.execute(text(f"INSERT INTO {TABLE} VALUES (:g, 'evil')"), {"g": gym_b})

        # Tenant setting is transaction-local: it does not leak to the next transaction.
        async with db.session() as s:
            current = (await s.execute(text("SELECT app_current_gym_id()"))).scalar_one()
        assert current is None
    finally:
        await db.dispose()


def test_celery_worker_round_trip() -> None:
    from app.background_tasks.heartbeat import ping

    assert ping.delay().get(timeout=15) == "pong"
