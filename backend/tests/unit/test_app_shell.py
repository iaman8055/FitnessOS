"""App shell behaviour that needs no infrastructure: health, middleware, error envelope."""

from collections.abc import Iterator

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.main import create_app


class Payload(BaseModel):
    name: str
    age: int


def _app_with_test_routes(settings: Settings | None = None) -> TestClient:
    app = create_app(settings)
    router = APIRouter()

    @router.post("/echo")
    async def echo(payload: Payload) -> Payload:
        return payload

    @router.get("/conflict")
    async def conflict() -> None:
        raise ConflictError("Already exists", code="DUPLICATE")

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    app.include_router(router, prefix="/_test")
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with _app_with_test_routes() as c:
        yield c


def test_live_ok(client: TestClient) -> None:
    for path in ("/health/live", "/api/v1/health/live"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_request_id_generated_and_echoed(client: TestClient) -> None:
    generated = client.get("/health/live").headers["x-request-id"]
    assert len(generated) == 36

    r = client.get("/health/live", headers={"X-Request-ID": "abc12345-from-nginx"})
    assert r.headers["x-request-id"] == "abc12345-from-nginx"


def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/health/live", headers={"X-Request-ID": "bad id\nwith newline"})
    assert r.headers["x-request-id"] != "bad id\nwith newline"


def test_security_headers(client: TestClient) -> None:
    h = client.get("/health/live").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["cache-control"] == "no-store"


def test_not_found_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "NOT_FOUND"
    assert err["request_id"] == r.headers["x-request-id"]


def test_validation_envelope(client: TestClient) -> None:
    r = client.post("/_test/echo", json={"name": "Riya", "age": "not-a-number"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert err["errors"][0]["field"] == "age"


def test_app_error_envelope(client: TestClient) -> None:
    r = client.get("/_test/conflict")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "DUPLICATE"
    assert r.json()["error"]["detail"] == "Already exists"


def test_unhandled_error_hides_internals(client: TestClient) -> None:
    r = client.get("/_test/boom")
    assert r.status_code == 500
    body = r.json()["error"]
    assert body["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in r.text


def test_ready_reports_failures_with_503() -> None:
    # Explicitly unreachable dependencies, independent of the surrounding environment.
    settings = get_settings().model_copy(
        update={
            "database_url": SecretStr("postgresql+asyncpg://x:y@127.0.0.1:1/none"),
            "redis_url": SecretStr("redis://127.0.0.1:1/0"),
            "s3_endpoint_url": "http://127.0.0.1:1",
        }
    )
    with _app_with_test_routes(settings) as c:
        r = c.get("/api/v1/health/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded"
    assert {"database", "redis", "storage", "worker"} <= body["checks"].keys()
    assert body["checks"]["database"]["status"] == "fail"
    assert body["checks"]["database"]["error"]  # exposed outside production


def test_ready_hides_error_details_in_production() -> None:
    settings = get_settings().model_copy(update={"environment": "production"})
    with _app_with_test_routes(settings) as c:
        body = c.get("/health/ready").json()
    assert all(check.get("error") is None for check in body["checks"].values())


def test_docs_disabled_in_production() -> None:
    settings = get_settings().model_copy(update={"environment": "production"})
    with _app_with_test_routes(settings) as c:
        assert c.get("/api/v1/openapi.json").status_code == 404
        assert c.get("/api/v1/docs").status_code == 404


def test_openapi_available_in_development(client: TestClient) -> None:
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    assert "/api/v1/health/ready" in r.json()["paths"]
