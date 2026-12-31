"""个人凭据原位换密。老凭据和旧小组件 Cookie 视为第一版。"""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None
_TABLES = ("dav_credentials", "mcp_tokens", "widget_tokens", "plugin_api_tokens")


def upgrade() -> None:
    """不移动记录或重签旧密钥。"""
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN key_version integer NOT NULL DEFAULT 1")


def downgrade() -> None:
    """防止回退后旧 Cookie 或旧确认重新有效。"""
    op.execute("LOCK TABLE " + ", ".join(_TABLES) + " IN ACCESS EXCLUSIVE MODE")
    for table in _TABLES:
        op.execute(f"""
            DO $$ BEGIN
                IF EXISTS (SELECT FROM {table} WHERE key_version <> 1) THEN
                    RAISE EXCEPTION 'rotated credential exists; cannot downgrade safely';
                END IF;
            END $$
        """)
        op.execute(f"ALTER TABLE {table} DROP COLUMN key_version")
