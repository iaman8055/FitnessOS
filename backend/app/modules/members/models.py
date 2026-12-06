"""Members: a person's record at one gym. ``gym_user_id`` is set once they have app access."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class MemberStatus(StrEnum):
    """Cached from the member's subscriptions by the memberships module."""

    NONE = "none"
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    FROZEN = "frozen"
    GRACE = "grace"
    EXPIRED = "expired"


class Member(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        Index(
            "uq_members_gym_id_member_code",
            "gym_id",
            "member_code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_members_gym_user_id",
            "gym_user_id",
            unique=True,
            postgresql_where=text("gym_user_id IS NOT NULL"),
        ),
        Index("ix_members_gym_id_status", "gym_id", "status"),
        ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["gym_id", "home_branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("sex IS NULL OR sex IN ('female', 'male', 'other')", name="sex"),
        CheckConstraint(r"phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$'", name="phone_e164"),
        CheckConstraint(
            "status IN ('none', 'scheduled', 'active', 'frozen', 'grace', 'expired')", name="status"
        ),
    )

    gym_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    member_code: Mapped[str] = mapped_column(String(32), nullable=False)
    home_branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(16))
    email: Mapped[str | None] = mapped_column(CITEXT)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    sex: Mapped[str | None] = mapped_column(String(8))
    # {"name": "...", "phone": "+91...", "relation": "..."}
    emergency_contact: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    joined_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=MemberStatus.NONE, server_default=MemberStatus.NONE
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name or ''}".strip()


class MemberNote(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "member_notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="CASCADE"
        ),
        Index("ix_member_notes_member_id", "member_id"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # staff = front office only; trainer = also visible to the member's trainers.
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="staff")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
