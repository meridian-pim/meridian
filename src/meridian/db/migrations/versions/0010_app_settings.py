"""app_settings: app_settings

Revision ID: 0010
Revises: 0009

只存**被显式改过**的键，删行 = 恢复描述符默认值；升级新增配置项不需要数据迁移。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE app_settings (
            key         TEXT        PRIMARY KEY,
            value       JSONB       NOT NULL,
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_by  BIGINT      REFERENCES users(id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_settings")
