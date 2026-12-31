"""分开记录 SDK 个人授权代次和启停代次，允许安全地再次启用。"""

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """原策略代次继续用于业务及配置；新代次仅绑定个人管理权限。"""
    op.execute("""
        CREATE FUNCTION advance_mcp_consent() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE policy text;
        BEGIN
            IF NOT starts_with(COALESCE(NEW.key, OLD.key), 'sdk_grant_') OR
               (TG_OP = 'UPDATE' AND OLD.value IS NOT DISTINCT FROM NEW.value) THEN
                RETURN NULL;
            END IF;
            policy := 'consent:' || COALESCE(NEW.plugin_id, OLD.plugin_id) || ':' ||
                      COALESCE(NEW.user_id, OLD.user_id);
            INSERT INTO mcp_policy_versions VALUES (policy, 1)
            ON CONFLICT (key) DO UPDATE SET version = mcp_policy_versions.version + 1;
            RETURN NULL;
        END $$;
    """)
    # 原 mcp_policy 触发器已对插件与用户组合加事务锁，两个代次同事务提交。
    op.execute("""
        CREATE TRIGGER mcp_user_consent AFTER INSERT OR UPDATE OR DELETE ON user_plugin_settings
        FOR EACH ROW EXECUTE FUNCTION advance_mcp_consent()
    """)


def downgrade() -> None:
    """回退期间无法记录授权撤销，阻止携带管理委托的有效令牌跨越回退。"""
    op.execute("LOCK TABLE mcp_tokens IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM mcp_tokens t, unnest(t.scopes) s
                       WHERE t.revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now())
                       AND s ~ '^plugin:[^:]+:(status|toggle|options|configure):') THEN
                RAISE EXCEPTION 'active plugin management grants; unsafe downgrade';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER mcp_user_consent ON user_plugin_settings")
    op.execute("DROP FUNCTION advance_mcp_consent()")
    op.execute("DELETE FROM mcp_policy_versions WHERE key LIKE 'consent:%'")
