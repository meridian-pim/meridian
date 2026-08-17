"""identity: users / dav_credentials

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE users (
            id              BIGSERIAL PRIMARY KEY,
            username        TEXT        NOT NULL,
            display_name    TEXT        NOT NULL,
            email           TEXT,
            password_hash   TEXT        NOT NULL,
            is_admin        BOOLEAN     NOT NULL DEFAULT FALSE,
            is_active       BOOLEAN     NOT NULL DEFAULT TRUE,
            default_tzid    TEXT        NOT NULL DEFAULT 'UTC',
            week_start      SMALLINT    NOT NULL DEFAULT 1,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at      TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_users_username
            ON users (lower(username)) WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE TABLE dav_credentials (
            id              BIGSERIAL PRIMARY KEY,
            user_id         BIGINT      NOT NULL REFERENCES users(id),
            label           TEXT        NOT NULL,
            password_hash   TEXT        NOT NULL,
            last_used_at    TIMESTAMPTZ,
            last_user_agent TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            revoked_at      TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX ix_dav_credentials_user_id ON dav_credentials (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dav_credentials")
    op.execute("DROP TABLE IF EXISTS users")
