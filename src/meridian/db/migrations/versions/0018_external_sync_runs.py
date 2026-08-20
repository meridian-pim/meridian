"""external_sync_runs: 外部源每次同步的计数历史

Revision ID: 0018
Revises: 0017
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE external_sync_runs (
            id             BIGSERIAL PRIMARY KEY,
            source_id      BIGINT      NOT NULL REFERENCES external_sources(id) ON DELETE CASCADE,
            started_at     TIMESTAMPTZ NOT NULL,
            finished_at    TIMESTAMPTZ NOT NULL,
            outcome        TEXT        NOT NULL,
            created_count  INTEGER     NOT NULL DEFAULT 0,
            updated_count  INTEGER     NOT NULL DEFAULT 0,
            deleted_count  INTEGER     NOT NULL DEFAULT 0,
            error          TEXT,
            CONSTRAINT ck_external_sync_runs_outcome
                CHECK (outcome IN ('success', 'failure', 'incomplete'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_external_sync_runs_source_started"
        " ON external_sync_runs (source_id, started_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_external_sync_runs_started_at ON external_sync_runs (started_at)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS external_sync_runs")
