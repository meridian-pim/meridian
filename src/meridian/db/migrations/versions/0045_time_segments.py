"""为工时段保存暂停状态和乐观并发版本，旧记录默认为未暂停。"""

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """增加轻量列，不改历史起止。"""
    op.execute("""
        ALTER TABLE time_records
        ADD COLUMN paused boolean NOT NULL DEFAULT false,
        ADD COLUMN timer_version bigint NOT NULL DEFAULT 1,
        ADD CONSTRAINT ck_time_records_pause_end CHECK (NOT paused OR ended_at IS NOT NULL)
    """)


def downgrade() -> None:
    """回退后暂停段保留为已结束工时，失去续计标记。"""
    op.execute("ALTER TABLE time_records DROP COLUMN paused, DROP COLUMN timer_version")
