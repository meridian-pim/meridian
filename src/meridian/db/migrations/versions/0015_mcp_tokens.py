"""mcp_tokens：MCP Bearer token（secret 的 argon2id）

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE mcp_tokens (
            id           BIGSERIAL    NOT NULL,
            user_id      BIGINT       NOT NULL,
            label        TEXT         NOT NULL,
            token_hash   TEXT         NOT NULL,
            last_used_at TIMESTAMPTZ,
            created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            revoked_at   TIMESTAMPTZ,
            CONSTRAINT pk_mcp_tokens PRIMARY KEY (id),
            CONSTRAINT fk_mcp_tokens_user_id_users FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )
    op.execute("CREATE INDEX ix_mcp_tokens_user_id ON mcp_tokens (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mcp_tokens")
