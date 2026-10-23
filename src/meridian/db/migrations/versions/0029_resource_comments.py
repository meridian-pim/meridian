"""资源评论 sidecar。"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """创建资源评论表与按目标时间排序的索引。"""
    op.execute(
        """
        CREATE TABLE resource_comments (
            id BIGSERIAL NOT NULL,
            resource_id BIGINT REFERENCES dav_resources(id) ON DELETE CASCADE,
            overlay_id BIGINT REFERENCES calendar_overlays(id) ON DELETE CASCADE,
            body TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_resource_comments PRIMARY KEY (id),
            CONSTRAINT ck_resource_comments_one_target
                CHECK ((resource_id IS NULL) <> (overlay_id IS NULL))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_resource_comments_resource_time
        ON resource_comments (resource_id, created_at, id)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_resource_comments_overlay_time
        ON resource_comments (overlay_id, created_at, id)
        """
    )


def downgrade() -> None:
    """删除资源评论表。"""
    op.execute("DROP TABLE IF EXISTS resource_comments")
