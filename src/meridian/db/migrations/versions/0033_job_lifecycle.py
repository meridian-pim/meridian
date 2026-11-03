"""扩展任务队列状态并支持任务依赖接力。

Revision ID: 0033
Revises: 0032
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """增加 waiting 状态、等待原因及 After 任务来源。"""
    op.execute("ALTER TABLE job_queue DROP CONSTRAINT ck_job_queue_state")
    op.execute(
        """
        ALTER TABLE job_queue
            ADD CONSTRAINT ck_job_queue_state
            CHECK (state IN ('pending','waiting','running','done','failed','cancelled'))
        """
    )
    op.execute("ALTER TABLE job_queue ADD COLUMN waiting_reason TEXT")
    op.execute("ALTER TABLE job_queue ADD COLUMN waiting_key TEXT")
    op.execute(
        """
        ALTER TABLE job_queue
            ADD COLUMN after_queue_id BIGINT REFERENCES job_queue(id) ON DELETE SET NULL
        """
    )
    op.execute("DROP INDEX uq_job_queue_dedupe_active")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_job_queue_dedupe_active
            ON job_queue (dedupe_key)
            WHERE dedupe_key IS NOT NULL AND state IN ('pending', 'waiting', 'running')
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_job_queue_after_dependency
            ON job_queue (after_queue_id, job_name)
            WHERE after_queue_id IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE INDEX ix_job_queue_waiting
            ON job_queue (state, priority DESC, run_after, id)
            WHERE state = 'waiting'
        """
    )
    op.execute("ALTER TABLE job_runs DROP CONSTRAINT ck_job_runs_trigger")
    op.execute(
        """
        ALTER TABLE job_runs
            ADD CONSTRAINT ck_job_runs_trigger
            CHECK (trigger IN ('cron','manual','on_change','hook','retry','startup','after'))
        """
    )


def downgrade() -> None:
    """回退时将等待项恢复为 pending，并把 After 运行来源改为 manual。"""
    op.execute("UPDATE job_queue SET state = 'pending' WHERE state = 'waiting'")
    op.execute("UPDATE job_runs SET trigger = 'manual' WHERE trigger = 'after'")
    op.execute("DROP INDEX ix_job_queue_waiting")
    op.execute("DROP INDEX uq_job_queue_after_dependency")
    op.execute("DROP INDEX uq_job_queue_dedupe_active")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_job_queue_dedupe_active
            ON job_queue (dedupe_key)
            WHERE dedupe_key IS NOT NULL AND state IN ('pending', 'running')
        """
    )
    op.execute("ALTER TABLE job_queue DROP CONSTRAINT ck_job_queue_state")
    op.execute(
        """
        ALTER TABLE job_queue
            ADD CONSTRAINT ck_job_queue_state
            CHECK (state IN ('pending','running','done','failed','cancelled'))
        """
    )
    op.execute("ALTER TABLE job_runs DROP CONSTRAINT ck_job_runs_trigger")
    op.execute(
        """
        ALTER TABLE job_runs
            ADD CONSTRAINT ck_job_runs_trigger
            CHECK (trigger IN ('cron','manual','on_change','hook','retry','startup'))
        """
    )
    op.execute("ALTER TABLE job_queue DROP COLUMN after_queue_id")
    op.execute("ALTER TABLE job_queue DROP COLUMN waiting_key")
    op.execute("ALTER TABLE job_queue DROP COLUMN waiting_reason")
