"""Add expiration metadata to existing user access credentials.

Revision ID: 0040
Revises: 0039
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable expiry columns without changing existing credentials."""
    op.execute("ALTER TABLE dav_credentials ADD COLUMN expires_at TIMESTAMPTZ")
    op.execute("ALTER TABLE mcp_tokens ADD COLUMN expires_at TIMESTAMPTZ")
    op.execute("ALTER TABLE widget_tokens ADD COLUMN expires_at TIMESTAMPTZ")


def downgrade() -> None:
    """Remove expiration metadata; credential hashes and rows remain untouched."""
    op.execute("ALTER TABLE widget_tokens DROP COLUMN expires_at")
    op.execute("ALTER TABLE mcp_tokens DROP COLUMN expires_at")
    op.execute("ALTER TABLE dav_credentials DROP COLUMN expires_at")
