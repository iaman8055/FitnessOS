"""Phase 9: fitness profiles, body metrics, foods (global seed + custom), nutrition targets,
versioned nutrition plans (meals → options → items), assignments, daily logs.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from app.database.rls import disable_tenant_rls_sql, enable_tenant_rls_sql
from app.modules.nutrition.food_library import GLOBAL_FOODS, food_id

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
N = sa.Numeric(7, 1)
TENANT_TABLES = (
    "member_fitness_profiles",
    "body_metrics",
    "nutrition_targets",
    "nutrition_plans",
    "nutrition_plan_versions",
    "nutrition_meals",
    "nutrition_meal_options",
    "nutrition_option_items",
    "nutrition_assignments",
    "nutrition_logs",
    "nutrition_log_meals",
    "nutrition_log_items",
)
MACROS = ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g")


def _id_gym() -> list[sa.Column]:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False),
    ]


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"))


def _member_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
    )


def _macros(nullable: bool = False) -> list[sa.Column]:
    return [sa.Column(m, N, nullable=nullable, server_default="0") for m in MACROS]


def upgrade() -> None:
    op.create_table(
        "member_fitness_profiles",
        *_id_gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("height_cm", sa.Numeric(5, 1)),
        sa.Column("activity_level", sa.String(16), nullable=False, server_default="light"),
        sa.Column("goal", sa.String(16), nullable=False, server_default="maintenance"),
        sa.Column("dietary_preference", sa.String(16)),
        sa.Column(
            "food_restrictions",
            pg.ARRAY(sa.String(40)),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "allergies", pg.ARRAY(sa.String(40)), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column(
            "medical_flags", pg.ARRAY(sa.String(32)), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("health_data_consent_at", TS),
        _user("updated_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "member_id"),
        _member_fk(),
        sa.CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 100 AND 250", name="height"),
        sa.CheckConstraint(
            "activity_level IN ('sedentary', 'light', 'moderate', 'active', 'very_active')",
            name="activity",
        ),
        sa.CheckConstraint("goal IN ('fat_loss', 'maintenance', 'muscle_gain')", name="goal"),
        sa.CheckConstraint(
            "dietary_preference IS NULL OR dietary_preference IN ('veg', 'vegan', 'eggetarian', 'non_veg', 'jain')",
            name="diet",
        ),
        sa.CheckConstraint(
            "cardinality(medical_flags) = 0 OR health_data_consent_at IS NOT NULL", name="consent"
        ),
    )

    op.create_table(
        "body_metrics",
        *_id_gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("measured_on", sa.Date(), nullable=False),
        *[
            sa.Column(c, sa.Numeric(5, 1))
            for c in ("weight_kg", "waist_cm", "hip_cm", "chest_cm", "arm_cm", "thigh_cm")
        ],
        sa.Column("body_fat_pct", sa.Numeric(4, 1)),
        sa.Column("notes", sa.String(300)),
        sa.Column("source", sa.String(8), nullable=False),
        _user("recorded_by"),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        _member_fk(),
        sa.CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 20 AND 350", name="weight"),
        sa.CheckConstraint(
            "body_fat_pct IS NULL OR body_fat_pct BETWEEN 2 AND 70", name="body_fat"
        ),
        sa.CheckConstraint("source IN ('member', 'staff')", name="source"),
    )
    op.create_index(
        "ix_body_metrics_member", "body_metrics", ["gym_id", "member_id", "measured_on"]
    )

    foods = op.create_table(
        "foods",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("gym_id", UUID, sa.ForeignKey("gyms.id", ondelete="RESTRICT")),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column(
            "diet_tags", pg.ARRAY(sa.String(16)), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("serving_name", sa.String(60), nullable=False),
        sa.Column("serving_grams", sa.Numeric(6, 1), nullable=False),
        *_macros(),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        _user("created_by"),
        *_ts(),
        sa.CheckConstraint("status IN ('active', 'archived')", name="status"),
        sa.CheckConstraint(
            "kcal >= 0 AND protein_g >= 0 AND carbs_g >= 0 AND fat_g >= 0 AND fiber_g >= 0",
            name="macros",
        ),
        sa.CheckConstraint("serving_grams > 0", name="serving"),
    )
    op.create_index("ix_foods_gym_id", "foods", ["gym_id"])
    op.execute(
        "CREATE UNIQUE INDEX uq_foods_scope_name ON foods "
        "(COALESCE(gym_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name))"
    )
    op.bulk_insert(
        foods,
        [
            {
                "id": food_id(name),
                "gym_id": None,
                "name": name,
                "category": category,
                "diet_tags": tags,
                "serving_name": serving,
                "serving_grams": grams,
                "kcal": kcal,
                "protein_g": protein,
                "carbs_g": carbs,
                "fat_g": fat,
                "fiber_g": fiber,
                "status": "active",
            }
            for name, category, tags, serving, grams, kcal, protein, carbs, fat, fiber in GLOBAL_FOODS
        ],
    )
    op.execute("ALTER TABLE foods ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE foods FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY foods_read ON foods FOR SELECT USING (gym_id IS NULL OR gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY foods_insert ON foods FOR INSERT WITH CHECK (gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY foods_update ON foods FOR UPDATE "
        "USING (gym_id = app_current_gym_id()) WITH CHECK (gym_id = app_current_gym_id())"
    )
    op.execute(
        "CREATE POLICY foods_delete ON foods FOR DELETE USING (gym_id = app_current_gym_id())"
    )

    op.create_table(
        "nutrition_targets",
        *_id_gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("kcal", sa.Integer(), nullable=False),
        sa.Column("protein_g", sa.Integer(), nullable=False),
        sa.Column("carbs_g", sa.Integer(), nullable=False),
        sa.Column("fat_g", sa.Integer(), nullable=False),
        sa.Column("fiber_g", sa.Integer()),
        sa.Column("calc_snapshot", pg.JSONB()),
        sa.Column("note", sa.String(300)),
        _user("set_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "member_id"),
        _member_fk(),
        sa.CheckConstraint("source IN ('calculated', 'manual')", name="source"),
        sa.CheckConstraint("kcal BETWEEN 800 AND 6000", name="kcal"),
    )

    op.create_table(
        "nutrition_plans",
        *_id_gym(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("diet", sa.String(16)),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("member_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("origin", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("current_version_id", UUID),
        _user("created_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        _member_fk(),
        sa.CheckConstraint("kind IN ('template', 'member')", name="kind"),
        sa.CheckConstraint("(kind = 'member') = (member_id IS NOT NULL)", name="member_kind"),
        sa.CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        sa.CheckConstraint("origin IN ('manual', 'ai_assisted')", name="origin"),
        sa.CheckConstraint(
            "diet IS NULL OR diet IN ('veg', 'vegan', 'eggetarian', 'non_veg', 'jain')", name="diet"
        ),
    )

    op.create_table(
        "nutrition_plan_versions",
        *_id_gym(),
        sa.Column("plan_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("kcal_target", sa.Integer()),
        sa.Column("protein_target_g", sa.Integer()),
        sa.Column("notes", sa.Text()),
        sa.Column("change_note", sa.String(300)),
        _user("author_id"),
        sa.Column("published_at", TS),
        _user("published_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("plan_id", "version_no"),
        sa.ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["nutrition_plans.gym_id", "nutrition_plans.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("status IN ('draft', 'published')", name="status"),
    )
    op.create_index(
        "uq_nutrition_plan_versions_draft",
        "nutrition_plan_versions",
        ["plan_id"],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )

    op.create_table(
        "nutrition_meals",
        *_id_gym(),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("time_of_day", sa.String(5)),
        sa.Column("notes", sa.String(300)),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("version_id", "position"),
        sa.ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["nutrition_plan_versions.gym_id", "nutrition_plan_versions.id"],
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "nutrition_meal_options",
        *_id_gym(),
        sa.Column("meal_id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("meal_id", "position"),
        sa.ForeignKeyConstraint(
            ["gym_id", "meal_id"],
            ["nutrition_meals.gym_id", "nutrition_meals.id"],
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "nutrition_option_items",
        *_id_gym(),
        sa.Column("option_id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("food_id", UUID, sa.ForeignKey("foods.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("food_name", sa.String(120), nullable=False),
        sa.Column("grams", sa.Numeric(6, 1), nullable=False),
        *_macros(),
        sa.ForeignKeyConstraint(
            ["gym_id", "option_id"],
            ["nutrition_meal_options.gym_id", "nutrition_meal_options.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("grams > 0 AND grams <= 2000", name="grams"),
    )
    op.create_index("ix_nutrition_option_items_option", "nutrition_option_items", ["option_id"])

    op.create_table(
        "nutrition_assignments",
        *_id_gym(),
        sa.Column("plan_id", UUID, nullable=False),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ended_at", TS),
        sa.Column("end_reason", sa.String(200)),
        _user("assigned_by"),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "plan_id"],
            ["nutrition_plans.gym_id", "nutrition_plans.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gym_id", "version_id"],
            ["nutrition_plan_versions.gym_id", "nutrition_plan_versions.id"],
            ondelete="RESTRICT",
        ),
        _member_fk(),
    )
    op.create_index(
        "uq_nutrition_assignments_active",
        "nutrition_assignments",
        ["gym_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )

    op.create_table(
        "nutrition_logs",
        *_id_gym(),
        sa.Column("member_id", UUID, nullable=False),
        sa.Column("log_date", sa.Date(), nullable=False),
        sa.Column("assignment_id", UUID),
        sa.Column("version_id", UUID),
        *_ts(),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("gym_id", "member_id", "log_date"),
        _member_fk(),
    )

    op.create_table(
        "nutrition_log_meals",
        *_id_gym(),
        sa.Column("log_id", UUID, nullable=False),
        sa.Column("meal_id", UUID, nullable=False),
        sa.Column("choice", sa.String(16), nullable=False),
        sa.Column("option_id", UUID),
        sa.Column("portion", sa.Numeric(3, 2), nullable=False, server_default="1"),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_macros(),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("gym_id", "id"),
        sa.UniqueConstraint("log_id", "meal_id"),
        sa.ForeignKeyConstraint(
            ["gym_id", "log_id"], ["nutrition_logs.gym_id", "nutrition_logs.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "choice IN ('planned', 'alternative', 'custom', 'skipped')", name="choice"
        ),
        sa.CheckConstraint("portion BETWEEN 0.25 AND 3", name="portion"),
    )

    op.create_table(
        "nutrition_log_items",
        *_id_gym(),
        sa.Column("log_meal_id", UUID, nullable=False),
        sa.Column("food_id", UUID, sa.ForeignKey("foods.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("food_name", sa.String(120), nullable=False),
        sa.Column("grams", sa.Numeric(6, 1), nullable=False),
        *_macros(),
        sa.ForeignKeyConstraint(
            ["gym_id", "log_meal_id"],
            ["nutrition_log_meals.gym_id", "nutrition_log_meals.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("grams > 0 AND grams <= 2000", name="grams"),
    )

    for table in TENANT_TABLES:
        op.create_index(f"ix_{table}_gym_id", table, ["gym_id"])
        for stmt in enable_tenant_rls_sql(table):
            op.execute(stmt)

    # Published nutrition versions are immutable (same guard functions as workouts, 0008).
    op.execute(
        "CREATE TRIGGER nutrition_plan_versions_immutable BEFORE UPDATE OR DELETE "
        "ON nutrition_plan_versions FOR EACH ROW EXECUTE FUNCTION fos_published_version_guard()"
    )
    op.execute(
        """
        CREATE FUNCTION fos_published_nutrition_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE v_status text;
        BEGIN
          SELECT status INTO v_status FROM nutrition_plan_versions
           WHERE id = CASE WHEN TG_OP = 'INSERT' THEN NEW.version_id ELSE OLD.version_id END;
          IF v_status = 'published' THEN
            RAISE EXCEPTION 'published nutrition versions are immutable' USING ERRCODE = '23514';
          END IF;
          RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END $$
        """
    )
    for table in ("nutrition_meals", "nutrition_meal_options", "nutrition_option_items"):
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION fos_published_nutrition_guard()"
        )


def downgrade() -> None:
    for table in ("nutrition_option_items", "nutrition_meal_options", "nutrition_meals"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
    op.execute(
        "DROP TRIGGER IF EXISTS nutrition_plan_versions_immutable ON nutrition_plan_versions"
    )
    op.execute("DROP FUNCTION IF EXISTS fos_published_nutrition_guard()")
    for table in reversed(TENANT_TABLES):
        for stmt in disable_tenant_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
    for policy in ("foods_read", "foods_insert", "foods_update", "foods_delete"):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON foods")
    op.drop_table("foods")
