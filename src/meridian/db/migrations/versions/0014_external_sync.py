"""dav_resources 外部 href 部分唯一索引；external_collections 时间戳

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE UNIQUE INDEX uq_dav_resources_external_href
            ON dav_resources (collection_id, external_href)
            WHERE deleted_at IS NULL AND external_href IS NOT NULL
        """
    )
    op.execute(
        """
        ALTER TABLE external_collections
            ADD COLUMN created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        """
    )
    op.execute(
        """
        ALTER TABLE external_collections
            ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_dav_resources_external_href")
    op.execute("ALTER TABLE external_collections DROP COLUMN updated_at")
    op.execute("ALTER TABLE external_collections DROP COLUMN created_at")
