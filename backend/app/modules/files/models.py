"""Tenant-scoped file metadata. Bytes live in the private bucket under
``gyms/{gym_id}/{purpose}/{file_id}`` (no user-controlled path segments, SECURITY.md §6)."""

import uuid
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class FileStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    REJECTED = "rejected"


class FilePurpose(StrEnum):
    GYM_LOGO = "gym_logo"


class StoredFile(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "files"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("object_key"),
        CheckConstraint("status IN ('pending', 'ready', 'rejected')", name="status"),
        CheckConstraint("purpose IN ('gym_logo')", name="purpose"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
    )

    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    object_key: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=FileStatus.PENDING, server_default=FileStatus.PENDING
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
