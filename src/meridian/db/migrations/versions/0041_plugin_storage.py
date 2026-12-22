"""插件实例、用户存储和用户运行摘要。

Revision ID: 0041
Revises: 0040
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """创建隔离的插件存储。"""
    op.execute("""
        CREATE TABLE plugin_storage (
            plugin_id TEXT NOT NULL, key TEXT NOT NULL, value JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_plugin_storage PRIMARY KEY (plugin_id, key)
        )
    """)
    op.execute("""
        CREATE TABLE user_plugin_storage (
            plugin_id TEXT NOT NULL, user_id BIGINT NOT NULL, key TEXT NOT NULL,
            value JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT pk_user_plugin_storage PRIMARY KEY (plugin_id, user_id, key),
            CONSTRAINT fk_user_plugin_storage_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE user_plugin_run_states (
            plugin_id TEXT NOT NULL, user_id BIGINT NOT NULL,
            last_attempt_at TIMESTAMPTZ NOT NULL, last_success_at TIMESTAMPTZ,
            error_code TEXT, counts JSONB NOT NULL,
            CONSTRAINT pk_user_plugin_run_states PRIMARY KEY (plugin_id, user_id),
            CONSTRAINT fk_user_plugin_run_states_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    """移除插件存储及其内容。"""
    op.execute("DROP TABLE user_plugin_run_states")
    op.execute("DROP TABLE user_plugin_storage")
    op.execute("DROP TABLE plugin_storage")
