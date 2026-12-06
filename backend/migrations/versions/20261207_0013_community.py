"""Phase 13: community feed (posts, reactions, comments, reports), notices + reads, events +
registrations, competitions + participants + manual score entries, achievements (Wall of
Fame), member privacy settings. All tenant-scoped with RLS (ADR-037).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TABLES = (
    "member_privacy_settings",
    "community_posts",
    "post_reactions",
    "post_comments",
    "content_reports",
    "notices",
    "notice_reads",
    "events",
    "event_registrations",
    "competitions",
    "competition_participants",
    "competition_score_entries",
    "achievements",
)


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _ts() -> list[sa.Column]:
    return [_created(), sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False)]


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))


def _fk(cols: list[str], target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["gym_id", *cols], [f"{target}.gym_id", f"{target}.id"], ondelete="RESTRICT"
    )


def upgrade() -> None:
    op.create_table(
        "member_privacy_settings",
        *_base(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("show_birthday", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("show_in_leaderboards", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.UniqueConstraint("gym_id", "member_id"),
        _fk(["member_id"], "members"),
    )
    op.create_table(
        "community_posts",
        *_base(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("author_gym_user_id", UUID),
        sa.Column("title", sa.String(120)),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("branch_id", UUID),
        sa.Column("ref_type", sa.String(16)),
        sa.Column("ref_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="published"),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_comments", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("published_at", TS, nullable=False),
        sa.Column("hidden_reason", sa.String(200)),
        _user("hidden_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _fk(["author_gym_user_id"], "gym_users"),
        sa.CheckConstraint(
            "kind IN ('announcement', 'trainer_post', 'achievement', 'event', 'competition')",
            name="kind",
        ),
        sa.CheckConstraint("status IN ('published', 'hidden')", name="status"),
    )
    op.create_index(
        "ix_community_posts_feed", "community_posts", ["gym_id", "status", "published_at"]
    )
    op.create_index(
        "uq_community_posts_ref",
        "community_posts",
        ["gym_id", "ref_type", "ref_id"],
        unique=True,
        postgresql_where=sa.text("ref_id IS NOT NULL"),
    )
    op.create_table(
        "post_reactions",
        *_base(),
        sa.Column("post_id", UUID, nullable=False),
        sa.Column("gym_user_id", UUID, nullable=False),
        sa.Column("reaction", sa.String(8), nullable=False),
        _created(),
        sa.UniqueConstraint("gym_id", "post_id", "gym_user_id"),
        _fk(["post_id"], "community_posts"),
        _fk(["gym_user_id"], "gym_users"),
        sa.CheckConstraint("reaction IN ('like', 'clap', 'fire', 'strong')", name="reaction"),
    )
    op.create_table(
        "post_comments",
        *_base(),
        sa.Column("post_id", UUID, nullable=False),
        sa.Column("author_gym_user_id", UUID, nullable=False),
        sa.Column("body", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="visible"),
        _user("hidden_by"),
        _created(),
        sa.UniqueConstraint("gym_id", "id"),
        _fk(["post_id"], "community_posts"),
        _fk(["author_gym_user_id"], "gym_users"),
        sa.CheckConstraint("status IN ('visible', 'hidden', 'deleted')", name="status"),
    )
    op.create_index("ix_post_comments_post", "post_comments", ["gym_id", "post_id", "created_at"])
    op.create_table(
        "content_reports",
        *_base(),
        sa.Column("target_type", sa.String(8), nullable=False),
        sa.Column("target_id", UUID, nullable=False),
        sa.Column("reporter_gym_user_id", UUID, nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("resolved_at", TS),
        _user("resolved_by"),
        sa.Column("outcome", sa.String(8)),
        _created(),
        sa.UniqueConstraint("gym_id", "target_type", "target_id", "reporter_gym_user_id"),
        _fk(["reporter_gym_user_id"], "gym_users"),
        sa.CheckConstraint("target_type IN ('post', 'comment')", name="target_type"),
        sa.CheckConstraint("outcome IS NULL OR outcome IN ('hidden', 'kept')", name="outcome"),
    )
    op.create_table(
        "notices",
        *_base(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.String(16), nullable=False, server_default="general"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="normal"),
        sa.Column("branch_ids", pg.ARRAY(UUID), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("publish_at", TS, nullable=False),
        sa.Column("expires_at", TS),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.CheckConstraint(
            "category IN ('general', 'schedule', 'holiday', 'maintenance', 'policy', 'offer')",
            name="category",
        ),
        sa.CheckConstraint("priority IN ('normal', 'important')", name="priority"),
        sa.CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        sa.CheckConstraint("expires_at IS NULL OR expires_at > publish_at", name="window"),
    )
    op.create_table(
        "notice_reads",
        *_base(),
        sa.Column("notice_id", UUID, nullable=False),
        sa.Column("gym_user_id", UUID, nullable=False),
        sa.Column("read_at", TS, nullable=False),
        sa.UniqueConstraint("gym_id", "notice_id", "gym_user_id"),
        _fk(["notice_id"], "notices"),
        _fk(["gym_user_id"], "gym_users"),
    )
    op.create_table(
        "events",
        *_base(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("branch_id", UUID),
        sa.Column("location", sa.String(200)),
        sa.Column("starts_at", TS, nullable=False),
        sa.Column("ends_at", TS, nullable=False),
        sa.Column("capacity", sa.Integer()),
        sa.Column("registration_closes_at", TS),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("cancel_reason", sa.String(200)),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="status"),
        sa.CheckConstraint("ends_at > starts_at", name="window"),
        sa.CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity"),
    )
    op.create_index("ix_events_starts", "events", ["gym_id", "starts_at"])
    op.create_table(
        "event_registrations",
        *_base(),
        sa.Column("event_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("queued_at", TS, nullable=False),
        *_ts(),
        sa.UniqueConstraint("gym_id", "event_id", "member_id"),
        _fk(["event_id"], "events"),
        _fk(["member_id"], "members"),
        sa.CheckConstraint(
            "status IN ('registered', 'waitlisted', 'cancelled', 'attended')", name="status"
        ),
    )
    op.create_table(
        "competitions",
        *_base(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("rules", sa.Text()),
        sa.Column("metric", sa.String(20), nullable=False),
        sa.Column("unit", sa.String(20)),
        sa.Column("aggregation", sa.String(8), nullable=False, server_default="sum"),
        sa.Column("branch_id", UUID),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "branch_id"], ["branches.gym_id", "branches.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "metric IN ('attendance_days', 'workout_sessions', 'manual')", name="metric"
        ),
        sa.CheckConstraint("aggregation IN ('sum', 'max', 'min')", name="aggregation"),
        sa.CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="status"),
        sa.CheckConstraint("ends_on >= starts_on", name="window"),
    )
    op.create_table(
        "competition_participants",
        *_base(),
        sa.Column("competition_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("withdrawn_at", TS),
        _created(),
        sa.UniqueConstraint("gym_id", "competition_id", "member_id"),
        _fk(["competition_id"], "competitions"),
        _fk(["member_id"], "members"),
    )
    op.create_table(
        "competition_score_entries",
        *_base(),
        sa.Column("competition_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.Column("recorded_on", sa.Date(), nullable=False),
        sa.Column("note", sa.String(200)),
        _user("entered_by"),
        sa.Column("voided_at", TS),
        _user("voided_by"),
        _created(),
        _fk(["competition_id"], "competitions"),
        _fk(["member_id"], "members"),
    )
    op.create_index(
        "ix_competition_scores",
        "competition_score_entries",
        ["gym_id", "competition_id", "member_id"],
    )
    op.create_table(
        "achievements",
        *_base(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.String(1000)),
        sa.Column("category", sa.String(16), nullable=False, server_default="milestone"),
        sa.Column("achieved_on", sa.Date(), nullable=False),
        sa.Column("submitted_by_member", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("approval_status", sa.String(16), nullable=False, server_default="pending"),
        _user("reviewed_by"),
        sa.Column("reviewed_at", TS),
        sa.Column("review_note", sa.String(200)),
        sa.Column("consent_at", TS),
        sa.Column("withdrawn_at", TS),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _fk(["member_id"], "members"),
        sa.CheckConstraint(
            "category IN ('milestone', 'attendance', 'transformation', 'competition', 'other')",
            name="category",
        ),
        sa.CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')", name="approval_status"
        ),
    )
    op.create_index("ix_achievements_member", "achievements", ["gym_id", "member_id"])

    for table in TABLES:
        op.create_index(f"ix_{table}_gym_id", table, ["gym_id"])
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
