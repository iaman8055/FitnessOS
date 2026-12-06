"""Report export jobs (Phase 16, ADR-040).

Gym exports carry ``gym_id`` and sit under tenant RLS like every tenant table. Platform exports
have ``gym_id`` NULL: no tenant policy ever matches them, and only the platform role reads them.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

EXPORT_STATUSES = ("queued", "running", "ready", "failed", "expired")


class ReportExport(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "report_exports"
    __table_args__ = (
        CheckConstraint("scope IN ('gym', 'platform')", name="scope"),
        CheckConstraint("format IN ('csv', 'pdf')", name="format"),
        CheckConstraint(
            "status IN ('queued', 'running', 'ready', 'failed', 'expired')", name="status"
        ),
        CheckConstraint("(scope = 'gym') = (gym_id IS NOT NULL)", name="scope_gym"),
        Index("ix_report_exports_requester", "gym_id", "requested_by", "created_at"),
        Index("ix_report_exports_expiry", "status", "expires_at"),
    )

    gym_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="CASCADE")
    )
    scope: Mapped[str] = mapped_column(String(8), nullable=False)
    report_key: Mapped[str] = mapped_column(String(48), nullable=False)
    format: Mapped[str] = mapped_column(String(4), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    sort: Mapped[str | None] = mapped_column(String(48))
    sort_desc: Mapped[bool | None] = mapped_column(Boolean)
    branch_scope: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(UUID(as_uuid=True)))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")
    row_count: Mapped[int | None] = mapped_column(Integer)
    object_key: Mapped[str | None] = mapped_column(String(300))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(String(300))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
