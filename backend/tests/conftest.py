import os

# Unit tests must not depend on a developer's .env: point at closed local ports by default.
# Integration tests (pytest -m integration) receive real URLs from the environment instead.
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://nobody:nopass@127.0.0.1:1/none")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
os.environ.setdefault("S3_ENDPOINT_URL", "http://127.0.0.1:1")
os.environ.setdefault("S3_ACCESS_KEY", "test")
os.environ.setdefault("S3_SECRET_KEY", "test")
os.environ.setdefault("LOG_JSON", "false")
os.environ.setdefault("JWT_KEYS", "test:test-only-signing-key-not-secret-0123456789")
os.environ.setdefault("EMAIL_BACKEND", "memory")
