"""Typed application settings loaded from environment variables (never hardcode secrets)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "staging", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- General -------------------------------------------------------------------------
    environment: Environment = "development"
    app_name: str = "FitnessOS API"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True
    docs_enabled: bool = True
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # --- PostgreSQL ----------------------------------------------------------------------
    # Runtime connection: role WITHOUT BYPASSRLS (tenant RLS applies).
    database_url: SecretStr
    # Migration connection: schema owner role.
    database_migration_url: SecretStr | None = None
    db_app_role: str = "fitnessos_app"
    db_platform_role: str = "fitnessos_platform"
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False
    health_check_timeout_seconds: float = 3.0

    # --- Redis / Celery ------------------------------------------------------------------
    redis_url: SecretStr
    celery_broker_url: SecretStr | None = None
    celery_result_backend: SecretStr | None = None

    # --- Object storage (S3-compatible) --------------------------------------------------
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_bucket: str = "fitnessos"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def broker_url(self) -> str:
        return (self.celery_broker_url or self.redis_url).get_secret_value()

    @property
    def result_backend(self) -> str:
        return (self.celery_result_backend or self.redis_url).get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
