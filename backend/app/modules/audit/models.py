"""Append-only audit log (SECURITY.md §10). The runtime roles have INSERT + SELECT only."""

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """``gym_id`` NULL = platform-level event (e.g. a failed login before any gym is known).

    Not a TenantMixin table: rows may have no gym. RLS still applies (migration 0002): reads see
    only the bound gym's rows; inserts must target the bound gym or NULL.
    """

    __tablename__ = "audit_logs"
    __tenant_scoped__ = True  # RLS-protected (nullable gym_id variant)
    # No INSERT ... RETURNING: Postgres checks RETURNED rows against the SELECT policy, which
    # only shows the bound gym's rows, so platform-level rows (gym_id NULL) would be rejected.
    __mapper_args__ = {"eager_defaults": False}  # noqa: RUF012
    __table_args__ = (
        Index("ix_audit_logs_gym_id_created_at", "gym_id", text("created_at DESC")),
        Index("ix_audit_logs_actor_user_id_created_at", "actor_user_id", text("created_at DESC")),
    )

    gym_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(128))
    # Actions taken by a platform admin inside a gym carry the support session (SECURITY §2).
    support_session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
