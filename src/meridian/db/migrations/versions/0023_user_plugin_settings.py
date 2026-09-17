"""user_plugin_settings —— 插件用户侧配置

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE user_plugin_settings (
            id          BIGSERIAL    NOT NULL,
            user_id     BIGINT       NOT NULL,
            plugin_id   TEXT         NOT NULL,
            key         TEXT         NOT NULL,
            value       JSONB        NOT NULL,
            updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_user_plugin_settings PRIMARY KEY (id),
            CONSTRAINT fk_user_plugin_settings_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id),
            CONSTRAINT uq_user_plugin_settings_user_plugin_key
                UNIQUE (user_id, plugin_id, key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_user_plugin_settings_user_plugin "
        "ON user_plugin_settings (user_id, plugin_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_plugin_settings")
