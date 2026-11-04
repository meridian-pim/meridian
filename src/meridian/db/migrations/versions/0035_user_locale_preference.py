"""为用户资料增加跨设备同步的界面语言偏好。"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """为现有用户设置跟随浏览器的默认偏好。"""
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN locale_preference TEXT NOT NULL DEFAULT 'auto'
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD CONSTRAINT ck_users_locale_preference
        CHECK (locale_preference IN ('auto', 'zh-CN', 'en-US'))
        """
    )


def downgrade() -> None:
    """移除用户资料中的界面语言偏好。"""
    op.execute("ALTER TABLE users DROP CONSTRAINT ck_users_locale_preference")
    op.execute("ALTER TABLE users DROP COLUMN locale_preference")
