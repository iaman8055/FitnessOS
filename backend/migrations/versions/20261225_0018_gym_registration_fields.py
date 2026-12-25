"""Gym registration: contact name, owner phone on invitations, underscores in web addresses.

Revision ID: 0018
Revises: 0017
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_SLUG = "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'"
NEW_SLUG = "slug ~ '^[a-z0-9]+([_-][a-z0-9]+)*$'"


def upgrade() -> None:
    op.add_column("gyms", sa.Column("contact_name", sa.String(120), nullable=True))
    op.add_column("invitations", sa.Column("phone", sa.String(16), nullable=True))
    op.drop_constraint(op.f("ck_gyms_slug_format"), "gyms", type_="check")
    op.create_check_constraint("slug_format", "gyms", NEW_SLUG)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_gyms_slug_format"), "gyms", type_="check")
    op.execute("UPDATE gyms SET slug = replace(slug, '_', '-') WHERE slug LIKE '%\\_%'")
    op.create_check_constraint("slug_format", "gyms", OLD_SLUG)
    op.drop_column("invitations", "phone")
    op.drop_column("gyms", "contact_name")
