"""error_log: 进程错误日志表

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE error_log (
            id          BIGSERIAL PRIMARY KEY,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            level       TEXT        NOT NULL,
            logger_name TEXT        NOT NULL DEFAULT '',
            event       TEXT        NOT NULL DEFAULT '',
            message     TEXT        NOT NULL DEFAULT '',
            source      TEXT        NOT NULL,
            plugin_id   TEXT,
            request_id  TEXT,
            job_name    TEXT,
            run_id      BIGINT,
            fields      JSONB       NOT NULL DEFAULT '{}'::jsonb
        )
        """
    )
    op.execute("CREATE INDEX ix_error_log_created_at ON error_log (created_at DESC)")
    op.execute("CREATE INDEX ix_error_log_source_created ON error_log (source, created_at DESC)")
    op.execute(
        """
        CREATE INDEX ix_error_log_plugin_created ON error_log (plugin_id, created_at DESC)
            WHERE plugin_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS error_log")
