"""time_records goal_polarity + target_ended_at

Revision ID: 0027
Revises: 0026
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE time_records
            ADD COLUMN goal_polarity TEXT,
            ADD COLUMN target_ended_at TIMESTAMPTZ
        """
    )
    op.execute(
        """
        ALTER TABLE time_records
            ADD CONSTRAINT ck_time_records_goal_polarity
            CHECK (
                goal_polarity IS NULL
                OR goal_polarity IN ('longer', 'shorter')
            )
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE time_records DROP CONSTRAINT IF EXISTS ck_time_records_goal_polarity"
    )
    op.execute("ALTER TABLE time_records DROP COLUMN IF EXISTS target_ended_at")
    op.execute("ALTER TABLE time_records DROP COLUMN IF EXISTS goal_polarity")
