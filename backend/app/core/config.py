"""Typed application settings loaded from environment variables (never hardcode secrets)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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
    # Platform-scope connection (BYPASSRLS role). Only platform code paths may use it.
    database_platform_url: SecretStr | None = None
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
    # Endpoint browsers use for presigned URLs (defaults to S3_ENDPOINT_URL).
    s3_public_endpoint_url: str | None = None
    max_upload_bytes: int = 5 * 1024 * 1024

    # --- Authentication (docs/SECURITY.md §2) --------------------------------------------
    # Keyring "kid:secret,kid:secret". The FIRST key signs; all keys verify (rotation).
    # Each secret >= 32 bytes: python -c "import secrets;print(secrets.token_urlsafe(48))"
    jwt_keys: SecretStr
    jwt_issuer: str = "fitnessos"
    jwt_audience: str = "fitnessos-api"
    access_token_ttl_seconds: int = 15 * 60
    refresh_ttl_member_days: int = 30
    refresh_ttl_staff_days: int = 7
    password_reset_ttl_minutes: int = 30
    invitation_ttl_days: int = 7
    # Secure cookies work on https and on http://localhost in current browsers.
    refresh_cookie_secure: bool = True
    authz_cache_ttl_seconds: int = 60
    support_session_max_minutes: int = 60

    # --- SaaS billing (Phase 4, manual invoicing) -------------------------------------
    platform_tax_label: str = "GST"
    platform_tax_rate_bp: int = 1800  # basis points: 1800 = 18 %
    invoice_due_days: int = 7
    # Seller details printed on invoices ("From"). Blank address/tax id lines are left out.
    billing_company_name: str = "FitnessOS"
    billing_company_address: str = ""
    billing_tax_id: str = ""
    billing_email: str = ""
    past_due_grace_days: int = 14
    # Self-serve gym signup with a trial (roadmap Q5: off by default).
    self_signup_enabled: bool = False
    self_signup_plan_code: str = "starter"
    api_rate_limit_per_minute: int = 300
    default_phone_country_code: str = "91"

    # --- Email -----------------------------------------------------------------------------
    # smtp (Mailpit in development) | memory (tests only) | console (logs recipient/subject only)
    email_backend: Literal["smtp", "memory", "console"] = "smtp"
    email_from: str = "FitnessOS <no-reply@fitnessos.local>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    smtp_timeout_seconds: float = 10.0
    # Absolute origin used in emailed links (reset password, invitations).
    public_app_url: str = "http://localhost:8080"

    # --- AI drafts (Phase 10) --------------------------------------------------------------
    # gemini | nvidia | fake (dev/test: deterministic drafts from the catalog) | disabled
    ai_provider: Literal["gemini", "nvidia", "fake", "disabled"] = "fake"
    gemini_api_key: SecretStr | None = None
    # NVIDIA API Catalog (build.nvidia.com) key "nvapi-..."; or a self-hosted NIM's base URL.
    nvidia_api_key: SecretStr | None = None
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"

    # --- Exercise tutorials --------------------------------------------------------------
    # YouTube Data API v3 key (Google Cloud > APIs > YouTube Data API v3). Optional: with it, the
    # member app embeds a tutorial video per exercise (looked up once, cached); without it,
    # members get a YouTube search link. Server-side only.
    youtube_api_key: SecretStr | None = None
    ai_model: str = "gemini-2.5-flash"
    ai_timeout_seconds: float = 90.0
    ai_temperature: float = 0.4
    # Redacted request/response bodies are deleted after this many days (tokens etc. are kept).
    ai_payload_retention_days: int = 90
    # Requests per gym user that may be queued or running at once.
    ai_max_in_flight_per_user: int = 3

    # --- WhatsApp Cloud API + integration secrets (Phase 14) ---------------------------------
    # meta (Graph API) | fake (dev/test: records sends, returns sample templates) | disabled
    whatsapp_provider: Literal["meta", "fake", "disabled"] = "fake"
    # Meta app secret: verifies X-Hub-Signature-256 on webhook POSTs.
    whatsapp_app_secret: SecretStr | None = None
    # Token you type into the Meta webhook setup; echoed back on the GET verification.
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_graph_url: str = "https://graph.facebook.com"
    whatsapp_graph_version: str = "v23.0"
    whatsapp_timeout_seconds: float = 15.0
    # Fernet keys ("key,key"; first encrypts, all decrypt) for third-party credentials stored in
    # the database (WhatsApp access tokens). python -c "from cryptography.fernet import Fernet;
    # print(Fernet.generate_key().decode())". Optional outside production (a key derived from
    # JWT_KEYS is used, so dev data is still not plaintext).
    integration_encryption_keys: SecretStr | None = None

    # --- Notifications (Phase 15) -----------------------------------------------------------
    # Web Push (VAPID). Generate with: python -m app.scripts.generate_vapid_keys
    # Unset = push is unavailable (in-app, email and WhatsApp still work).
    webpush_vapid_public_key: str | None = None
    webpush_vapid_private_key: SecretStr | None = None
    # Contact the push services can reach (RFC 8292 "sub"): mailto: or https: URL.
    webpush_subject: str = "mailto:support@fitnessos.local"
    notification_max_attempts: int = 5

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @field_validator(
        "database_url", "database_migration_url", "database_platform_url", mode="before"
    )
    @classmethod
    def _force_asyncpg(cls, value: object) -> object:
        # Providers (Supabase, Heroku, ...) hand out "postgres(ql)://" URLs; SQLAlchemy 2.1 maps
        # those to psycopg, which isn't installed. The app is async-only, so pin asyncpg.
        if isinstance(value, str):
            for prefix in ("postgresql://", "postgres://", "postgresql+psycopg://"):
                if value.startswith(prefix):
                    return "postgresql+asyncpg://" + value[len(prefix) :]
        return value

    @field_validator(
        "gemini_api_key",
        "nvidia_api_key",
        "youtube_api_key",
        "smtp_username",
        "smtp_password",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "integration_encryption_keys",
        "webpush_vapid_public_key",
        "webpush_vapid_private_key",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # "KEY=" in an env file means "not configured", not an empty secret.
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        # Parse eagerly so a malformed keyring fails at startup, not on the first login.
        self.signing_keys()
        if self.ai_provider == "gemini" and self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is required when AI_PROVIDER=gemini")
        if self.ai_provider == "nvidia" and self.nvidia_api_key is None:
            raise ValueError("NVIDIA_API_KEY is required when AI_PROVIDER=nvidia")
        if self.is_production:
            if self.email_backend != "smtp":
                raise ValueError(
                    "EMAIL_BACKEND must be smtp in production (fakes are dev/test only)"
                )
            if self.ai_provider == "fake":
                raise ValueError("AI_PROVIDER=fake is for development and tests only")
            if self.whatsapp_provider == "fake":
                raise ValueError("WHATSAPP_PROVIDER=fake is for development and tests only")
            if self.whatsapp_provider == "meta" and (
                self.whatsapp_app_secret is None
                or self.whatsapp_verify_token is None
                or self.integration_encryption_keys is None
            ):
                raise ValueError(
                    "WHATSAPP_PROVIDER=meta needs WHATSAPP_APP_SECRET, WHATSAPP_VERIFY_TOKEN "
                    "and INTEGRATION_ENCRYPTION_KEYS"
                )
            if not self.refresh_cookie_secure:
                raise ValueError("REFRESH_COOKIE_SECURE cannot be disabled in production")
        return self

    def signing_keys(self) -> dict[str, bytes]:
        """Ordered kid → secret map. Raises ValueError on a malformed or weak keyring."""
        keys: dict[str, bytes] = {}
        for entry in self.jwt_keys.get_secret_value().split(","):
            kid, sep, secret = entry.strip().partition(":")
            if not sep or not kid or not secret:
                raise ValueError("JWT_KEYS entries must look like 'kid:secret'")
            if len(secret.encode()) < 32:
                raise ValueError(f"JWT key '{kid}' is shorter than 32 bytes")
            keys[kid] = secret.encode()
        if not keys:
            raise ValueError("JWT_KEYS must contain at least one key")
        return keys

    @property
    def refresh_cookie_name(self) -> str:
        # __Host- prefix: Secure, Path=/, no Domain → cookie can't be set by a sibling subdomain.
        return "__Host-fos_rt" if self.refresh_cookie_secure else "fos_rt"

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
