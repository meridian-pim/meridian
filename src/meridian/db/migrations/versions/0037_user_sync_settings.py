"""保存用户的离线同步设置。"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """新增用户同步设置，空对象由接口补全默认值。"""
    op.execute("ALTER TABLE users ADD COLUMN sync_settings JSONB NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    """删除用户同步设置。"""
    op.execute("ALTER TABLE users DROP COLUMN sync_settings")
