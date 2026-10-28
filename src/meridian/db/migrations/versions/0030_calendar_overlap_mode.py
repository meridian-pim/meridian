"""为用户资料增加可跨设备同步的日历重叠显示模式。"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """为现有与新用户设置叠加显示的默认模式。"""
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN calendar_overlap_mode TEXT NOT NULL DEFAULT 'overlay'
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD CONSTRAINT ck_users_calendar_overlap_mode
        CHECK (calendar_overlap_mode IN ('overlay', 'separate', 'readable'))
        """
    )


def downgrade() -> None:
    """移除用户资料中的日历重叠显示模式。"""
    op.execute("ALTER TABLE users DROP CONSTRAINT ck_users_calendar_overlap_mode")
    op.execute("ALTER TABLE users DROP COLUMN calendar_overlap_mode")
