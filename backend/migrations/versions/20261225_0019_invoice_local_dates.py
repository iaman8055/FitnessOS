"""Invoice periods in the gym's own calendar, with an inclusive end date.

Invoices issued before this took the UTC date of the period boundaries, so a period starting
just after midnight in India showed the previous day (6 Dec instead of 7 Dec). Invoices for a
subscription's current period are recomputed from it; older ones have no source to rebuild from.

Revision ID: 0019
Revises: 0018
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        WITH fixed AS (
            SELECT pi.id,
                   (s.current_period_start AT TIME ZONE g.timezone)::date AS first_day,
                   GREATEST(
                       (s.current_period_start AT TIME ZONE g.timezone)::date,
                       (s.current_period_end AT TIME ZONE g.timezone)::date - 1
                   ) AS last_day
            FROM platform_invoices pi
            JOIN gym_subscriptions s ON s.id = pi.subscription_id
            JOIN gyms g ON g.id = pi.gym_id
            WHERE s.current_period_start IS NOT NULL
              AND s.current_period_end IS NOT NULL
              AND pi.period_start = (s.current_period_start AT TIME ZONE 'UTC')::date
              AND pi.period_end = (s.current_period_end AT TIME ZONE 'UTC')::date
        )
        UPDATE platform_invoices pi
        SET period_start = f.first_day,
            period_end = f.last_day,
            line_items = jsonb_set(
                pi.line_items,
                '{0,description}',
                to_jsonb(
                    regexp_replace(
                        pi.line_items->0->>'description',
                        '\\d{4}-\\d{2}-\\d{2} to \\d{4}-\\d{2}-\\d{2}$',
                        f.first_day::text || ' to ' || f.last_day::text
                    )
                )
            ),
            updated_at = now()
        FROM fixed f
        WHERE pi.id = f.id
        """
    )


def downgrade() -> None:
    # Display-only data correction; nothing to undo.
    pass
