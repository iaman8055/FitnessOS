"""Enquiry CRM (Phase 14, ADR-038): leads, scheduled follow-ups and an activity timeline.

A lead is a prospect, not a member: it never gets app access and is not counted against the
member limit. Conversion creates the member (plus optional membership, payment and trainer) in
one transaction and links ``converted_member_id``.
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
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin

LEAD_STATUSES = (
    "new",
    "contacted",
    "visit_scheduled",
    "interested",
    "follow_up",
    "converted",
    "lost",
)
OPEN_STATUSES = frozenset(LEAD_STATUSES) - {"converted", "lost"}
LEAD_SOURCES = (
    "walk_in",
    "phone_call",
    "whatsapp",
    "website",
    "referral",
    "social_media",
    "other",
)
FOLLOWUP_CHANNELS = ("call", "whatsapp", "visit", "sms", "email", "other")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _fk(cols: list[str], target: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["gym_id", *cols], [f"{target}.gym_id", f"{target}.id"], ondelete="RESTRICT"
    )


def _user() -> Any:
    return ForeignKey("users.id", ondelete="SET NULL")


class Lead(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _fk(["branch_id"], "branches"),
        _fk(["assigned_to"], "gym_users"),
        _fk(["converted_member_id"], "members"),
        _fk(["interested_plan_id"], "membership_plans"),
        CheckConstraint(f"status IN ({_in(LEAD_STATUSES)})", name="status"),
        CheckConstraint(f"source IN ({_in(LEAD_SOURCES)})", name="source"),
        CheckConstraint(
            "(status = 'converted') = (converted_member_id IS NOT NULL)", name="converted"
        ),
        Index("ix_leads_pipeline", "gym_id", "status", "next_followup_at"),
        Index("ix_leads_phone", "gym_id", "phone"),
        Index("ix_leads_assigned", "gym_id", "assigned_to"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="walk_in")
    interest: Mapped[str | None] = mapped_column(String(200))
    preferred_duration: Mapped[str | None] = mapped_column(String(40))
    interested_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # gym_user
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    # Earliest open follow-up (denormalised for the pipeline and the "due" list).
    next_followup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    visit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    converted_member_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Recorded consent for business-initiated WhatsApp templates (and its withdrawal).
    whatsapp_opt_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    whatsapp_opt_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user())


class LeadFollowup(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "lead_followups"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _fk(["lead_id"], "leads"),
        _fk(["assigned_to"], "gym_users"),
        CheckConstraint(f"channel IN ({_in(FOLLOWUP_CHANNELS)})", name="channel"),
        Index(
            "ix_lead_followups_open",
            "gym_id",
            "due_at",
            postgresql_where=text("done_at IS NULL AND cancelled_at IS NULL"),
        ),
        Index("ix_lead_followups_lead", "gym_id", "lead_id"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="call")
    note: Mapped[str | None] = mapped_column(String(500))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(500))
    done_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 15: the "follow-up due" notification was sent.
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user())


class LeadActivity(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    """Append-only timeline: creation, status changes, notes, follow-ups, assignment,
    consent changes, conversion. WhatsApp messages have their own table."""

    __tablename__ = "lead_activities"
    __table_args__ = (
        _fk(["lead_id"], "leads"),
        Index("ix_lead_activities_lead", "gym_id", "lead_id", "created_at"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    body: Mapped[str | None] = mapped_column(String(1000))
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user())
