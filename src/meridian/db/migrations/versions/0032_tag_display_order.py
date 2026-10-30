"""为用户标签增加统一的显示顺序。

Revision ID: 0032
Revises: 0031
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """按标签管理页现有的显示名顺序初始化每个用户的标签顺序。"""
    op.execute("ALTER TABLE tags ADD COLUMN sort_order INTEGER")
    op.execute(
        """
        WITH ranked_tags AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY user_id
                    ORDER BY lower(display_name), name, id
                ) - 1 AS sort_order
            FROM tags
        )
        UPDATE tags
        SET sort_order = ranked_tags.sort_order
        FROM ranked_tags
        WHERE tags.id = ranked_tags.id
        """
    )
    op.execute("ALTER TABLE tags ALTER COLUMN sort_order SET DEFAULT 0")
    op.execute("ALTER TABLE tags ALTER COLUMN sort_order SET NOT NULL")
    op.execute("CREATE INDEX ix_tags_user_sort_order ON tags (user_id, sort_order, id)")


def downgrade() -> None:
    """移除标签显示顺序字段和索引。"""
    op.execute("DROP INDEX IF EXISTS ix_tags_user_sort_order")
    op.execute("ALTER TABLE tags DROP COLUMN IF EXISTS sort_order")
