"""保存设备计时操作、提交回执与待处理冲突。"""

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """追加操作日志，原生工时不回填、不认领。"""
    op.execute("""
        CREATE TABLE timer_operations (
            id bigserial PRIMARY KEY,
            user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            plugin_id text NOT NULL,
            device_id bigint NOT NULL,
            op_id text NOT NULL,
            fingerprint text NOT NULL,
            link_id text NOT NULL,
            intent jsonb NOT NULL,
            occurred_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            reason text,
            mapping_key text,
            resource_id bigint,
            record_id bigint,
            record_version bigint,
            version bigint,
            UNIQUE (user_id, plugin_id, op_id, device_id, fingerprint),
            CONSTRAINT ck_timer_operations_result CHECK (
                reason IS NOT NULL OR (
                    mapping_key IS NOT NULL AND resource_id IS NOT NULL AND
                    record_id IS NOT NULL AND record_version IS NOT NULL AND version IS NOT NULL
                )
            )
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_timer_operations_original
        ON timer_operations (user_id, plugin_id, op_id)
        WHERE reason IS DISTINCT FROM 'op_id_reused'
    """)
    op.execute("""
        CREATE INDEX ix_timer_operations_head ON timer_operations (user_id, id)
        WHERE reason IS NULL
    """)
    op.execute("""
        CREATE INDEX ix_timer_operations_pending
        ON timer_operations (user_id, plugin_id, device_id, id) WHERE reason IS NOT NULL
    """)


def downgrade() -> None:
    """原生工时保留。回退前停用写入并备份日志，丢失回执后不可自动重放。"""
    op.drop_table("timer_operations")
