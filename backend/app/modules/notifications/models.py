"""Notifications (Phase 6 in-app inbox; Phase 15 adds channels, ADR-039).

``notifications`` is the in-app inbox row; ``notification_deliveries`` is the outbox for the
external channels (email, WhatsApp, Web Push), written in the same transaction as the
notification and sent by the ``notifications.dispatch`` worker with retries.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class Notification(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        # Producers pass a dedupe key so scheduled jobs can re-run safely.
        UniqueConstraint("gym_id", "dedupe_key"),
        Index(
            "ix_notifications_user_unread",
            "gym_id",
            "user_id",
            "created_at",
            postgresql_where=text("read_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    dedupe_key: Mapped[str | None] = mapped_column(String(160))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


DELIVERY_STATUSES = ("queued", "sending", "sent", "delivered", "read", "failed", "skipped")


def _user_fk() -> ForeignKey:
    return ForeignKey("users.id", ondelete="CASCADE")


class NotificationPreference(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Only choices that differ from the catalog default are meaningful; all are stored."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        UniqueConstraint("gym_id", "user_id", "type", "channel"),
        CheckConstraint("channel IN ('email', 'whatsapp', 'push')", name="channel"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), _user_fk(), nullable=False)
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)


class NotificationDelivery(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("gym_id", "notification_id", "channel"),
        CheckConstraint("channel IN ('email', 'whatsapp', 'push')", name="channel"),
        CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'delivered', 'read', 'failed', 'skipped')",
            name="status",
        ),
        Index(
            "ix_notification_deliveries_due",
            "gym_id",
            "next_attempt_at",
            postgresql_where=text("status = 'queued'"),
        ),
        Index("ix_notification_deliveries_ref", "gym_id", "provider_ref"),
        Index("ix_notification_deliveries_recent", "gym_id", "created_at"),
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_ref: Mapped[str | None] = mapped_column(String(128))
    recipient: Mapped[str | None] = mapped_column(String(64))  # masked, for the delivery log
    last_error: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint("gym_id", "endpoint_hash"),
        Index("ix_push_subscriptions_user", "gym_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), _user_fk(), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(100), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MessageTemplate(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Gym overrides per (type, channel). in_app: title/body; email: subject/body; whatsapp:
    approved template name + language + which variables fill {{1}}, {{2}}…; ``enabled=False``
    switches the channel off for that type gym-wide."""

    __tablename__ = "message_templates"
    __table_args__ = (
        UniqueConstraint("gym_id", "type", "channel"),
        CheckConstraint("channel IN ('in_app', 'email', 'whatsapp', 'push')", name="channel"),
    )

    type: Mapped[str] = mapped_column(String(48), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    subject: Mapped[str | None] = mapped_column(String(160))
    body: Mapped[str | None] = mapped_column(Text)
    wa_template_name: Mapped[str | None] = mapped_column(String(512))
    wa_language: Mapped[str | None] = mapped_column(String(15))
    wa_params: Mapped[list[str] | None] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
