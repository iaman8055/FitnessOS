"""Phase 8: exercise library, workout plans/versions/days/exercises, assignments, logs.

- ``exercises`` holds the global library (gym_id NULL, seeded here before RLS is enabled) and
  gyms' custom exercises. Policies: read global + own; write own only.
- Published versions are immutable: triggers reject UPDATE/DELETE of a published version and
  any INSERT/UPDATE/DELETE of its days or day exercises.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql
from app.modules.workouts.library import GLOBAL_EXERCISES, exercise_id

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
TENANT_TABLES = (
    "workout_plans",
    "workout_plan_versions",
    "workout_days",
    "workout_day_exercises",
    "workout_assignments",
    "workout_logs",
    "workout_set_logs",
)


def _gym() -> sa.Column:
    return sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))


def upgrade() -> None:
    exercises = op.create_table(
        "exercises",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT")),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("primary_muscle", sa.String(40), nullable=False),
        sa.Column(
            "secondary_muscles",
            pg.ARRAY(sa.String(40)),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "equipment", pg.ARRAY(sa.String(40)), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("difficulty", sa.String(16), nullable=False, server_default="beginner"),
        sa.Column("is_unilateral", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "instructions", pg.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("video_url", sa.String(300)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        _user("created_by"),
        *_ts(),
        sa.CheckConstraint(
            "category IN ('strength', 'cardio', 'mobility', 'core', 'plyometric')", name="category"
        ),
        sa.CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')", name="difficulty"
        ),
        sa.CheckConstraint("status IN ('active', 'archived')", name="status"),
    )
    op.create_index("ix_exercises_gym_id", "exercises", ["gym_id"])
    op.execute(
        "CREATE UNIQUE INDEX uq_exercises_scope_name ON exercises "
        "(COALESCE(gym_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name))"
    )
    op.bulk_insert(
        exercises,
        [
            {
                "id": exercise_id(name),
                "gym_id": None,
                "name": name,
                "category": category,
                "primary_muscle": primary,
                "secondary_muscles": secondary,
                "equipment": equipment,
                "difficulty": difficulty,
                "is_unilateral": unilateral,
                "instructions": [],
                "status": "active",
            }
            for name, category, primary, secondary, equipment, difficulty, unilateral in GLOBAL_EXERCISES
        ],
    )
    op.execute("ALTER TABLE exercises ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE exercises FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY exercises_read ON exercises FOR SELECT "
        "USING (gym_id IS NULL OR gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY exercises_insert ON exercises FOR INSERT "
        "WITH CHECK (gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY exercises_update ON exercises FOR UPDATE "
        "USING (gym_id = app_current_gym_id()) WITH CHECK (gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY exercises_delete ON exercises FOR DELETE USING (gym_id = app_current_gym_id())"
    )

    op.create_table(
        "workout_plans",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("goal", sa.String(16), nullable=False, server_default="general"),
        sa.Column("level", sa.String(16), nullable=False, server_default="beginner"),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("member_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("origin", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("current_version_id", UUID),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("kind IN ('template', 'member')", name="kind"),
        sa.CheckConstraint("(kind = 'member') = (member_id IS NOT NULL)", name="member_kind"),
        sa.CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        sa.CheckConstraint("origin IN ('manual', 'ai_assisted')", name="origin"),
        sa.CheckConstraint(
            "goal IN ('strength', 'hypertrophy', 'fat_loss', 'endurance', 'general')", name="goal"
        ),
        sa.CheckConstraint("level IN ('beginner', 'intermediate', 'advanced')", name="level"),
    )
    op.create_index("ix_workout_plans_gym_id", "workout_plans", ["gym_id"])

    op.create_table(
        "workout_plan_versions",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("plan_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("weeks", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("split_name", sa.String(80)),
        sa.Column("notes", sa.Text()),
        sa.Column("change_note", sa.String(300)),
        _user("author_id"),
        sa.Column("published_at", TS),
        _user("published_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("plan_id", "version_no"),
        sa.ForeignKeyConstraint(
            ["gym_id", "plan_id"], ["workout_plans.gym_id", "workout_plans.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("status IN ('draft', 'published')", name="status"),
        sa.CheckConstraint("weeks BETWEEN 1 AND 52", name="weeks"),
    )
    op.create_index("ix_workout_plan_versions_gym_id", "workout_plan_versions", ["gym_id"])
    op.create_index(
        "uq_workout_plan_versions_draft",
        "workout_plan_versions",
        ["plan_id"],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )

    op.create_table(
        "workout_days",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("est_duration_min", sa.Integer()),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("version_id", "day_index"),
        sa.ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["workout_plan_versions.gym_id", "workout_plan_versions.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_workout_days_gym_id", "workout_days", ["gym_id"])

    op.create_table(
        "workout_day_exercises",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("day_id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column(
            "exercise_id", UUID, sa.ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("sets", sa.Integer(), nullable=False),
        sa.Column("reps", sa.String(20), nullable=False),
        sa.Column("load", sa.String(40)),
        sa.Column("rest_sec", sa.Integer()),
        sa.Column("tempo", sa.String(12)),
        sa.Column("superset", sa.String(2)),
        sa.Column("notes", sa.String(300)),
        sa.Column(
            "alternative_exercise_ids",
            pg.ARRAY(UUID),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("day_id", "position"),
        sa.ForeignKeyConstraint(
            ["gym_id", "day_id"], ["workout_days.gym_id", "workout_days.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("sets BETWEEN 1 AND 20", name="sets"),
        sa.CheckConstraint("rest_sec IS NULL OR rest_sec BETWEEN 0 AND 900", name="rest"),
    )
    op.create_index("ix_workout_day_exercises_gym_id", "workout_day_exercises", ["gym_id"])
    op.create_index(
        "ix_workout_day_exercises_version", "workout_day_exercises", ["gym_id", "version_id"]
    )

    op.create_table(
        "workout_assignments",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("plan_id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date()),
        sa.Column("ended_at", TS),
        sa.Column("end_reason", sa.String(200)),
        _user("assigned_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "plan_id"], ["workout_plans.gym_id", "workout_plans.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["workout_plan_versions.gym_id", "workout_plan_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="dates"),
    )
    op.create_index("ix_workout_assignments_gym_id", "workout_assignments", ["gym_id"])
    op.create_index(
        "uq_workout_assignments_active",
        "workout_assignments",
        ["gym_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )

    op.create_table(
        "workout_logs",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("assignment_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("day_id", UUID, nullable=False),
        sa.Column("performed_on", sa.Date(), nullable=False),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("completed_at", TS),
        sa.Column("status", sa.String(16), nullable=False, server_default="in_progress"),
        sa.Column("perceived_effort", sa.Integer()),
        sa.Column("notes", sa.String(500)),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "assignment_id"],
            ["workout_assignments.gym_id", "workout_assignments.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "day_id"], ["workout_days.gym_id", "workout_days.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("status IN ('in_progress', 'completed', 'abandoned')", name="status"),
        sa.CheckConstraint(
            "perceived_effort IS NULL OR perceived_effort BETWEEN 1 AND 10", name="rpe"
        ),
    )
    op.create_index("ix_workout_logs_gym_id", "workout_logs", ["gym_id"])
    op.create_index(
        "ix_workout_logs_member", "workout_logs", ["gym_id", "member_id", "performed_on"]
    )

    op.create_table(
        "workout_set_logs",
        sa.Column("id", UUID, primary_key=True),
        _gym(),
        sa.Column("log_id", UUID, nullable=False),
        sa.Column("day_exercise_id", UUID, nullable=False),
        sa.Column(
            "exercise_id", UUID, sa.ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("set_no", sa.Integer(), nullable=False),
        sa.Column("reps", sa.Integer()),
        sa.Column("weight_kg", sa.Numeric(6, 2)),
        sa.Column("duration_sec", sa.Integer()),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("logged_at", TS, nullable=False),
        sa.UniqueConstraint("log_id", "day_exercise_id", "set_no"),
        sa.ForeignKeyConstraint(
            ["gym_id", "log_id"], ["workout_logs.gym_id", "workout_logs.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("set_no BETWEEN 1 AND 20", name="set_no"),
        sa.CheckConstraint("reps IS NULL OR reps BETWEEN 0 AND 1000", name="reps"),
        sa.CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 0 AND 1000", name="weight"),
    )
    op.create_index("ix_workout_set_logs_gym_id", "workout_set_logs", ["gym_id"])
    op.create_index("ix_workout_set_logs_exercise", "workout_set_logs", ["gym_id", "exercise_id"])

    for table in TENANT_TABLES:
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)

    # --- immutability of published versions (ADR-008) -----------------------------------
    op.execute(
        """
        CREATE FUNCTION fos_published_version_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status = 'published' THEN
            RAISE EXCEPTION 'published workout versions are immutable' USING ERRCODE = '23514';
          END IF;
          RETURN COALESCE(NEW, OLD);
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER workout_plan_versions_immutable BEFORE UPDATE OR DELETE "
        "ON workout_plan_versions FOR EACH ROW EXECUTE FUNCTION fos_published_version_guard()"
    )
    op.execute(
        """
        CREATE FUNCTION fos_published_content_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE v_status text;
        BEGIN
          SELECT status INTO v_status FROM workout_plan_versions
           WHERE id = CASE WHEN TG_OP = 'INSERT' THEN NEW.version_id ELSE OLD.version_id END;
          IF v_status = 'published' THEN
            RAISE EXCEPTION 'published workout versions are immutable' USING ERRCODE = '23514';
          END IF;
          RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END $$
        """
    )
    for table in ("workout_days", "workout_day_exercises"):
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION fos_published_content_guard()"
        )


def downgrade() -> None:
    for table in ("workout_day_exercises", "workout_days"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
    op.execute("DROP TRIGGER IF EXISTS workout_plan_versions_immutable ON workout_plan_versions")
    op.execute("DROP FUNCTION IF EXISTS fos_published_content_guard()")
    op.execute("DROP FUNCTION IF EXISTS fos_published_version_guard()")
    for table in reversed(TENANT_TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    for policy in ("exercises_read", "exercises_insert", "exercises_update", "exercises_delete"):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON exercises")
    op.drop_table("exercises")
