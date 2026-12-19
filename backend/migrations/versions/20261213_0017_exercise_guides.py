"""Exercise how-to steps for the global library (member exercise tutorials).

Fills ``exercises.instructions`` for global rows that have none, from
``app.modules.workouts.guides``. Gym-owned exercises and rows already edited are left alone.

Revision ID: 0017
Revises: 0016
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.modules.workouts.guides import GUIDES
from app.modules.workouts.library import exercise_id

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _update(rows: list[dict[str, object]], only_empty: bool) -> None:
    # Global rows (gym_id NULL) are read-only under the FORCEd tenant policies, which also bind the
    # table owner; lift FORCE for this statement only (the owner is then exempt) and restore it.
    op.execute("ALTER TABLE exercises NO FORCE ROW LEVEL SECURITY")
    stmt = sa.text(
        "UPDATE exercises SET instructions = :steps, updated_at = now() "
        "WHERE id = :id AND gym_id IS NULL"
        + (" AND cardinality(instructions) = 0" if only_empty else "")
    )
    for row in rows:
        op.get_bind().execute(stmt, row)
    op.execute("ALTER TABLE exercises FORCE ROW LEVEL SECURITY")


def upgrade() -> None:
    _update(
        [{"id": exercise_id(name), "steps": steps} for name, steps in GUIDES.items()],
        only_empty=True,
    )


def downgrade() -> None:
    _update([{"id": exercise_id(name), "steps": []} for name in GUIDES], only_empty=False)
