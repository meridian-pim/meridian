"""MCP 授权范围和策略代次。NULL 仅代表冻结的旧版能力。"""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """撤回再开启也要使旧委托失效，包括首次插入、删除和批量清理。"""
    op.execute(
        "ALTER TABLE mcp_tokens ADD scopes text[], ADD scope_version bigint NOT NULL DEFAULT 1"
    )
    op.execute("CREATE TABLE mcp_policy_versions (key text PRIMARY KEY, version bigint NOT NULL)")
    op.execute("""
        CREATE FUNCTION advance_mcp_policy() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            setting text;
            policy text;
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.value IS NOT DISTINCT FROM NEW.value THEN
                RETURN NULL;
            END IF;
            setting := COALESCE(NEW.key, OLD.key);
            IF TG_TABLE_NAME = 'user_plugin_settings' THEN
                IF setting <> 'plugin.enabled' AND NOT starts_with(setting, 'sdk_grant_') THEN
                    RETURN NULL;
                END IF;
                policy := COALESCE(NEW.plugin_id, OLD.plugin_id) || ':' ||
                          COALESCE(NEW.user_id, OLD.user_id);
            ELSIF setting ~ '^plugin[.][a-z0-9_]+[.](enabled|sdk_policy|sdk_audience)$' THEN
                policy := split_part(setting, '.', 2);
            ELSIF starts_with(setting, 'mcp.') THEN
                policy := '*';
            ELSE
                RETURN NULL;
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('mcp.policy.' || policy, 0));
            INSERT INTO mcp_policy_versions VALUES (policy, 1)
            ON CONFLICT (key) DO UPDATE SET version = mcp_policy_versions.version + 1;
            RETURN NULL;
        END $$
    """)
    for table in ("app_settings", "user_plugin_settings"):
        op.execute(f"""
            CREATE TRIGGER mcp_policy AFTER INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION advance_mcp_policy()
        """)


def downgrade() -> None:
    """旧代码不识别插件委托，须先吊销全部仍有效的令牌。"""
    op.execute("LOCK TABLE mcp_tokens IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM mcp_tokens WHERE revoked_at IS NULL
                       AND (expires_at IS NULL OR expires_at > now())) THEN
                RAISE EXCEPTION 'active MCP credentials exist; unsafe downgrade';
            END IF;
        END $$
    """)
    for table in ("app_settings", "user_plugin_settings"):
        op.execute(f"DROP TRIGGER mcp_policy ON {table}")
    op.execute("DROP FUNCTION advance_mcp_policy()")
    op.execute("DROP TABLE mcp_policy_versions")
    op.execute("ALTER TABLE mcp_tokens DROP scopes, DROP scope_version")
