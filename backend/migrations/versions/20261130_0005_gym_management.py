"""Phase 5: gym branding columns.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("gyms", sa.Column("about", sa.Text()))
    op.add_column("gyms", sa.Column("website", sa.String(200)))
    op.add_column("gyms", sa.Column("brand_color", sa.String(7)))
    op.execute(
        "ALTER TABLE gyms ADD CONSTRAINT ck_gyms_brand_color CHECK (brand_color ~ '^#[0-9a-f]{6}$')"
    )
    op.execute("ALTER TABLE gyms ADD CONSTRAINT ck_gyms_about_length CHECK (length(about) <= 1000)")


def downgrade() -> None:
    op.execute("ALTER TABLE gyms DROP CONSTRAINT ck_gyms_about_length")
    op.execute("ALTER TABLE gyms DROP CONSTRAINT ck_gyms_brand_color")
    for column in ("brand_color", "website", "about"):
        op.drop_column("gyms", column)
