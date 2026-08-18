"""idempotency_keys: MCP / REST client_token 幂等

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE idempotency_keys (
            id            BIGSERIAL PRIMARY KEY,
            user_id       BIGINT      NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            scope         TEXT        NOT NULL,
            client_token  TEXT        NOT NULL,
            resource_id   BIGINT      REFERENCES dav_resources(id) ON DELETE RESTRICT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_idempotency_keys_user_id_scope_client_token
                UNIQUE (user_id, scope, client_token)
        )
        """
    )
    op.execute("CREATE INDEX ix_idempotency_keys_user_id ON idempotency_keys (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS idempotency_keys")
