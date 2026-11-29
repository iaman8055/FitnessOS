import uuid

from app.core.config import Settings
from app.core.ids import new_id
from app.core.logging import REDACTED, redact_processor
from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql


def test_redaction_masks_sensitive_keys_recursively() -> None:
    event = {
        "event": "login",
        "password": "hunter2",
        "user": {"email": "a@b.c", "name": "Riya", "tokens": ["x"]},
        "headers": [{"Authorization": "Bearer abc"}],
        "count": 3,
    }
    out = redact_processor(None, "info", event)
    assert out["password"] == REDACTED
    assert out["user"]["email"] == REDACTED
    assert out["user"]["tokens"] == REDACTED
    assert out["user"]["name"] == "Riya"
    assert out["headers"][0]["Authorization"] == REDACTED
    assert out["count"] == 3


def test_uuid7_is_time_ordered() -> None:
    ids = [new_id() for _ in range(50)]
    assert all(isinstance(i, uuid.UUID) and i.version == 7 for i in ids)
    assert ids == sorted(ids)


def test_cors_origins_parsed_from_csv() -> None:
    s = Settings(
        database_url="postgresql+asyncpg://x@y/z",
        redis_url="redis://localhost",
        cors_origins="http://localhost:3000, http://localhost:8080",
    )
    assert s.cors_origins == ["http://localhost:3000", "http://localhost:8080"]


def test_secrets_are_not_rendered() -> None:
    s = Settings(
        database_url="postgresql+asyncpg://u:supersecret@h/d",
        redis_url="redis://localhost",
    )
    assert "supersecret" not in repr(s)
    assert s.broker_url == "redis://localhost"


def test_rls_sql_is_fail_closed_and_forced() -> None:
    sql = enable_tenant_rls_sql("members")
    assert 'ALTER TABLE "members" FORCE ROW LEVEL SECURITY' in sql
    assert any("USING (gym_id = app_current_gym_id())" in s for s in sql)
    assert any("WITH CHECK (gym_id = app_current_gym_id())" in s for s in sql)
    assert disable_tenant_rls_sql("members")[0].startswith("DROP POLICY IF EXISTS")
