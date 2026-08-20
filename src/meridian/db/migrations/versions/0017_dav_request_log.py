"""dav_request_log: DAV 调试请求日志

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dav_request_log (
            id            BIGSERIAL PRIMARY KEY,
            user_id       BIGINT,
            method        TEXT        NOT NULL,
            path          TEXT        NOT NULL,
            depth         TEXT,
            status_code   INTEGER     NOT NULL,
            duration_ms   INTEGER     NOT NULL,
            request_body  TEXT        NOT NULL DEFAULT '',
            response_body TEXT        NOT NULL DEFAULT '',
            user_agent    TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX ix_dav_request_log_created_at ON dav_request_log (created_at DESC)")
    op.execute("CREATE INDEX ix_dav_request_log_user_id ON dav_request_log (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dav_request_log")
