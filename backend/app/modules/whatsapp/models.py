"""WhatsApp Business (Phase 14, ADR-038): one connected Cloud API number per gym, synced
templates, and conversations per contact phone with their messages.

Webhooks are routed to a gym through ``integration_credentials`` (kind ``whatsapp_phone``,
lookup key ``wa:<phone_number_id>``), a global table, so the tenant never comes from the payload.
The access token is stored encrypted (``app.core.secretbox``).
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

from app.database.base import Base, CreatedAtMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


def _fk(cols: list[str], target: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["gym_id", *cols], [f"{target}.gym_id", f"{target}.id"], ondelete="RESTRICT"
    )


class WhatsAppAccount(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "whatsapp_accounts"
    __table_args__ = (
        UniqueConstraint("gym_id"),
        # Not unique: a number can move between gyms. Live routing uniqueness is enforced by
        # integration_credentials (one unrevoked "wa:<id>" key).
        Index("ix_whatsapp_accounts_phone_number_id", "phone_number_id"),
        CheckConstraint("status IN ('active', 'error', 'disconnected')", name="status"),
    )

    waba_id: Mapped[str] = mapped_column(String(32), nullable=False)
    phone_number_id: Mapped[str] = mapped_column(String(32), nullable=False)
    display_phone: Mapped[str | None] = mapped_column(String(32))
    verified_name: Mapped[str | None] = mapped_column(String(120))
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    token_hint: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    last_error: Mapped[str | None] = mapped_column(String(300))
    templates_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connected_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class WhatsAppTemplate(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "whatsapp_templates"
    __table_args__ = (UniqueConstraint("gym_id", "name", "language"),)

    name: Mapped[str] = mapped_column(String(512), nullable=False)
    language: Mapped[str] = mapped_column(String(15), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    param_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    components: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WhatsAppConversation(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """One per contact phone. ``last_inbound_at`` drives the 24 h customer-service window."""

    __tablename__ = "whatsapp_conversations"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("gym_id", "contact_phone"),
        _fk(["lead_id"], "leads"),
        _fk(["member_id"], "members"),
        Index("ix_whatsapp_conversations_recent", "gym_id", "last_message_at"),
    )

    contact_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(120))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    member_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_preview: Mapped[str | None] = mapped_column(String(120))
    unread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The contact replied STOP: nothing is sent until they reply START.
    opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppMessage(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        _fk(["conversation_id"], "whatsapp_conversations"),
        CheckConstraint("direction IN ('in', 'out')", name="direction"),
        CheckConstraint(
            "status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed')",
            name="status",
        ),
        Index(
            "uq_whatsapp_messages_wamid",
            "gym_id",
            "wamid",
            unique=True,
            postgresql_where=text("wamid IS NOT NULL"),
        ),
        Index("ix_whatsapp_messages_conversation", "gym_id", "conversation_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    wamid: Mapped[str | None] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(16), nullable=False, default="text")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    template_name: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(String(300))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
