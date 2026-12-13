"""用户级插件 API Token 与权限范围。

Revision ID: 0038
Revises: 0037
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """创建仅存摘要、绑定用户和权限范围的插件 API Token 表。"""
    op.execute(
        """
        CREATE TABLE plugin_api_tokens (
            id           BIGSERIAL    NOT NULL,
            user_id      BIGINT       NOT NULL,
            label        TEXT         NOT NULL,
            token_hash   TEXT         NOT NULL,
            scopes       JSONB        NOT NULL DEFAULT '[]'::jsonb,
            expires_at   TIMESTAMPTZ,
            last_used_at TIMESTAMPTZ,
            created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            revoked_at   TIMESTAMPTZ,
            CONSTRAINT pk_plugin_api_tokens PRIMARY KEY (id),
            CONSTRAINT fk_plugin_api_tokens_user_id_users
                FOREIGN KEY (user_id) REFERENCES users(id),
            CONSTRAINT ck_plugin_api_tokens_scopes_array
                CHECK (jsonb_typeof(scopes) = 'array')
        )
        """
    )
    op.execute("CREATE INDEX ix_plugin_api_tokens_user_id ON plugin_api_tokens (user_id)")


def downgrade() -> None:
    """删除插件 API Token。"""
    op.execute("DROP TABLE IF EXISTS plugin_api_tokens")
