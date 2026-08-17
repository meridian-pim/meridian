"""tags / resource_tags

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tags (
            id           BIGSERIAL PRIMARY KEY,
            user_id      BIGINT      NOT NULL REFERENCES users(id),
            name         TEXT        NOT NULL,
            display_name TEXT        NOT NULL,
            color        TEXT,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX uq_tags_name ON tags (user_id, name)")
    op.execute(
        """
        CREATE TABLE resource_tags (
            resource_id BIGINT NOT NULL REFERENCES dav_resources(id) ON DELETE CASCADE,
            tag_id      BIGINT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            PRIMARY KEY (resource_id, tag_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_resource_tags_tag ON resource_tags (tag_id, resource_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS resource_tags")
    op.execute("DROP TABLE IF EXISTS tags")
