"""为用户保存 Highlights 专属配置。

Revision ID: 0034
Revises: 0033
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """在用户行上新增 Highlights 模板与年份范围配置。"""
    op.execute("ALTER TABLE users ADD COLUMN highlight_settings JSONB NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    """移除用户 Highlights 配置列。"""
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS highlight_settings")
