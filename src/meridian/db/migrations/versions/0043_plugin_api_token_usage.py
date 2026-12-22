"""为个人访问令牌记录最近一次调用的元数据。"""

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """为旧令牌保留原使用时间，新增字段默认为 NULL。"""
    op.execute(
        """
        ALTER TABLE plugin_api_tokens
            ADD COLUMN last_used_ip TEXT,
            ADD COLUMN last_used_user_agent TEXT,
            ADD COLUMN last_used_route TEXT
        """
    )


def downgrade() -> None:
    """移除令牌上的调用元数据字段，保留凭据及审计记录。"""
    op.execute(
        """
        ALTER TABLE plugin_api_tokens
            DROP COLUMN last_used_route,
            DROP COLUMN last_used_user_agent,
            DROP COLUMN last_used_ip
        """
    )
