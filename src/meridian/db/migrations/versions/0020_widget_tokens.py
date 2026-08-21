"""widget_tokens：Widget Bearer / cookie token（secret 的 argon2id）

Revision ID: 0020
Revises: 0019
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE widget_tokens (
            id            BIGSERIAL    NOT NULL,
            user_id       BIGINT       NOT NULL,
            label         TEXT         NOT NULL,
            token_hash    TEXT         NOT NULL,
            allowed_cidrs TEXT         NOT NULL DEFAULT '',
            last_used_at  TIMESTAMPTZ,
            created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            revoked_at    TIMESTAMPTZ,
            CONSTRAINT pk_widget_tokens PRIMARY KEY (id),
            CONSTRAINT fk_widget_tokens_user_id_users FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )
    op.execute("CREATE INDEX ix_widget_tokens_user_id ON widget_tokens (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS widget_tokens")
