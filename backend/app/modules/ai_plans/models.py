"""AI generation requests and the registry of prompt template versions (DATABASE_DESIGN §3.7).

Template bodies live in ``prompts/*.md``; each (key, version) is registered with its checksum the
first time it is used, so every request records exactly which template produced it.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, UUIDPrimaryKeyMixin


class AiPromptTemplate(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Global (no tenant): one row per template version ever used."""

    __tablename__ = "ai_prompt_templates"
    __table_args__ = (UniqueConstraint("key", "version"),)

    key: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)


class AiGenerationRequest(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "ai_generation_requests"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("kind IN ('workout', 'nutrition', 'alternatives')", name="kind"),
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        Index("ix_ai_generation_requests_month", "gym_id", "created_at"),
        Index(
            "ix_ai_generation_requests_open",
            "requested_by",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    member_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    requested_by_gym_user: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_prompt_templates.id", ondelete="RESTRICT")
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_redacted: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validation_errors: Mapped[list[str] | None] = mapped_column(JSONB)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_plan_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
