"""audit: audit_log

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE audit_log (
            id          BIGSERIAL PRIMARY KEY,
            user_id     BIGINT,
            actor_type  TEXT        NOT NULL,
            action      TEXT        NOT NULL,
            target_type TEXT,
            target_id   BIGINT,
            source      TEXT,
            ip          INET,
            user_agent  TEXT,
            detail      JSONB       NOT NULL DEFAULT '{}',
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX ix_audit_log_time ON audit_log (created_at DESC)")
    op.execute("CREATE INDEX ix_audit_log_user ON audit_log (user_id, created_at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit_log")
