"""Community (Phase 13, ADR-037): feed posts, reactions, comments, reports, notices, events,
competitions, achievements (Wall of Fame) and member privacy settings.

People are referenced by ``gym_user_id`` for anything a staff user or a member can do (react,
comment, read a notice) and by ``member_id`` for member-only records (registrations,
participation, achievements). Privacy defaults are conservative: birthdays hidden, achievements
never public without the member's consent, leaderboards show first name + initial only.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


def _fk(cols: list[str], target: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["gym_id", *cols], [f"{target}.gym_id", f"{target}.id"], ondelete="RESTRICT"
    )


class MemberPrivacySettings(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "member_privacy_settings"
    __table_args__ = (UniqueConstraint("gym_id", "member_id"), _fk(["member_id"], "members"))

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    show_birthday: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    show_in_leaderboards: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CommunityPost(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "community_posts"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _fk(["author_gym_user_id"], "gym_users"),
        CheckConstraint(
            "kind IN ('announcement', 'trainer_post', 'achievement', 'event', 'competition')",
            name="kind",
        ),
        CheckConstraint("status IN ('published', 'hidden')", name="status"),
        Index("ix_community_posts_feed", "gym_id", "status", "published_at"),
        Index(
            "uq_community_posts_ref",
            "gym_id",
            "ref_type",
            "ref_id",
            unique=True,
            postgresql_where=text("ref_id IS NOT NULL"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    author_gym_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    title: Mapped[str | None] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ref_type: Mapped[str | None] = mapped_column(String(16))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="published")
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_comments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hidden_reason: Mapped[str | None] = mapped_column(String(200))
    hidden_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class PostReaction(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "post_reactions"
    __table_args__ = (
        UniqueConstraint("gym_id", "post_id", "gym_user_id"),
        _fk(["post_id"], "community_posts"),
        _fk(["gym_user_id"], "gym_users"),
        CheckConstraint("reaction IN ('like', 'clap', 'fire', 'strong')", name="reaction"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reaction: Mapped[str] = mapped_column(String(8), nullable=False)


class PostComment(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "post_comments"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _fk(["post_id"], "community_posts"),
        _fk(["author_gym_user_id"], "gym_users"),
        CheckConstraint("status IN ('visible', 'hidden', 'deleted')", name="status"),
        Index("ix_post_comments_post", "gym_id", "post_id", "created_at"),
    )

    post_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False, default="visible")
    hidden_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class ContentReport(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "content_reports"
    __table_args__ = (
        UniqueConstraint("gym_id", "target_type", "target_id", "reporter_gym_user_id"),
        _fk(["reporter_gym_user_id"], "gym_users"),
        CheckConstraint("target_type IN ('post', 'comment')", name="target_type"),
        CheckConstraint("outcome IS NULL OR outcome IN ('hidden', 'kept')", name="outcome"),
    )

    target_type: Mapped[str] = mapped_column(String(8), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reporter_gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    outcome: Mapped[str | None] = mapped_column(String(8))


class Notice(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "notices"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        CheckConstraint(
            "category IN ('general', 'schedule', 'holiday', 'maintenance', 'policy', 'offer')",
            name="category",
        ),
        CheckConstraint("priority IN ('normal', 'important')", name="priority"),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        CheckConstraint("expires_at IS NULL OR expires_at > publish_at", name="window"),
    )

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False, default="general")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    branch_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    publish_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 15: when an important notice was pushed to members (once, when it goes live).
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class NoticeRead(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "notice_reads"
    __table_args__ = (
        UniqueConstraint("gym_id", "notice_id", "gym_user_id"),
        _fk(["notice_id"], "notices"),
        _fk(["gym_user_id"], "gym_users"),
    )

    notice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GymEvent(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="status"),
        CheckConstraint("ends_at > starts_at", name="window"),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity"),
        Index("ix_events_starts", "gym_id", "starts_at"),
    )

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    location: Mapped[str | None] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    capacity: Mapped[int | None] = mapped_column(Integer)
    registration_closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class EventRegistration(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "event_registrations"
    __table_args__ = (
        UniqueConstraint("gym_id", "event_id", "member_id"),
        _fk(["event_id"], "events"),
        _fk(["member_id"], "members"),
        CheckConstraint(
            "status IN ('registered', 'waitlisted', 'cancelled', 'attended')", name="status"
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Competition(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "competitions"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        CheckConstraint(
            "metric IN ('attendance_days', 'workout_sessions', 'manual')", name="metric"
        ),
        ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("aggregation IN ('sum', 'max', 'min')", name="aggregation"),
        CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="status"),
        CheckConstraint("ends_on >= starts_on", name="window"),
    )

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    rules: Mapped[str | None] = mapped_column(Text)
    metric: Mapped[str] = mapped_column(String(20), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(20))
    aggregation: Mapped[str] = mapped_column(String(8), nullable=False, default="sum")
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class CompetitionParticipant(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "competition_participants"
    __table_args__ = (
        UniqueConstraint("gym_id", "competition_id", "member_id"),
        _fk(["competition_id"], "competitions"),
        _fk(["member_id"], "members"),
    )

    competition_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CompetitionScoreEntry(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    """Manual scores only; audited, voided rather than edited."""

    __tablename__ = "competition_score_entries"
    __table_args__ = (
        _fk(["competition_id"], "competitions"),
        _fk(["member_id"], "members"),
        Index("ix_competition_scores", "gym_id", "competition_id", "member_id"),
    )

    competition_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    recorded_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    entered_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Achievement(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """Public (Wall of Fame) only when approved by staff AND consented to by the member, and not
    withdrawn. Staff-created ones start approved and wait for consent; member-submitted ones
    carry consent and wait for approval."""

    __tablename__ = "achievements"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        _fk(["member_id"], "members"),
        CheckConstraint(
            "category IN ('milestone', 'attendance', 'transformation', 'competition', 'other')",
            name="category",
        ),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')", name="approval_status"
        ),
        Index("ix_achievements_member", "gym_id", "member_id"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    category: Mapped[str] = mapped_column(String(16), nullable=False, default="milestone")
    achieved_on: Mapped[date] = mapped_column(Date, nullable=False)
    submitted_by_member: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approval_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(String(200))
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
