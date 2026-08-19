"""dav_client_stats: 按 User-Agent 聚合的 DAV 访问计数

Revision ID: 0019
Revises: 0018
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dav_client_stats (
            user_agent    TEXT        PRIMARY KEY,
            request_count BIGINT      NOT NULL DEFAULT 0,
            last_seen_at  TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_dav_client_stats_last_seen"
        " ON dav_client_stats (last_seen_at DESC, user_agent DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dav_client_stats")
