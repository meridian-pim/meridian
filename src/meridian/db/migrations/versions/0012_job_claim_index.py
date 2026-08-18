"""jobs: ix_job_queue_claim 改为 priority 优先

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_job_queue_claim")
    op.execute(
        """
        CREATE INDEX ix_job_queue_claim
            ON job_queue (state, priority DESC, run_after, id)
            WHERE state = 'pending'
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_job_queue_claim")
    op.execute(
        """
        CREATE INDEX ix_job_queue_claim
            ON job_queue (state, run_after, priority DESC, id)
            WHERE state = 'pending'
        """
    )
