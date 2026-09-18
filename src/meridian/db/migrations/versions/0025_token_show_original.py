"""dav_credentials / mcp_tokens 增加 show_original。

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE dav_credentials
            ADD COLUMN show_original BOOLEAN NOT NULL DEFAULT FALSE
        """
    )
    op.execute(
        """
        ALTER TABLE mcp_tokens
            ADD COLUMN show_original BOOLEAN NOT NULL DEFAULT FALSE
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE mcp_tokens DROP COLUMN IF EXISTS show_original")
    op.execute("ALTER TABLE dav_credentials DROP COLUMN IF EXISTS show_original")
