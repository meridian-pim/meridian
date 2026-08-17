"""jobs: job_queue / job_runs

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE job_queue (
            id                   BIGSERIAL PRIMARY KEY,
            job_name             TEXT        NOT NULL,
            payload              JSONB       NOT NULL DEFAULT '{}',
            dedupe_key           TEXT,
            state                TEXT        NOT NULL DEFAULT 'pending',
            priority             INTEGER     NOT NULL DEFAULT 0,
            run_after            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            attempts             INTEGER     NOT NULL DEFAULT 0,
            max_attempts         INTEGER     NOT NULL DEFAULT 3,
            locked_by            TEXT,
            locked_at            TIMESTAMPTZ,
            cancel_requested_at  TIMESTAMPTZ,
            last_error           TEXT,
            enqueued_by          TEXT,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_job_queue_state CHECK (state IN ('pending','running','done','failed','cancelled'))
        )
        """
    )
    # 同一 dedupe_key 在 pending/running 时只允许一条（NULL 不参与 unique）
    op.execute(
        """
        CREATE UNIQUE INDEX uq_job_queue_dedupe_active
            ON job_queue (dedupe_key)
            WHERE dedupe_key IS NOT NULL AND state IN ('pending', 'running')
        """
    )
    op.execute(
        """
        CREATE INDEX ix_job_queue_claim
            ON job_queue (state, run_after, priority DESC, id)
            WHERE state = 'pending'
        """
    )
    op.execute(
        """
        CREATE TABLE job_runs (
            id             BIGSERIAL PRIMARY KEY,
            job_name       TEXT        NOT NULL,
            queue_id       BIGINT      REFERENCES job_queue(id) ON DELETE SET NULL,
            trigger        TEXT        NOT NULL,
            status         TEXT        NOT NULL,
            attempt        INTEGER     NOT NULL DEFAULT 1,
            started_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at    TIMESTAMPTZ,
            duration_ms    INTEGER,
            heartbeat_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            progress       JSONB       NOT NULL DEFAULT '{}',
            checkpoint     JSONB,
            stats          JSONB       NOT NULL DEFAULT '{}',
            error          TEXT,
            actor_id       BIGINT      REFERENCES users(id),
            worker_id      TEXT,
            CONSTRAINT ck_job_runs_trigger CHECK (trigger IN ('cron','manual','on_change','hook','retry','startup')),
            CONSTRAINT ck_job_runs_status CHECK (status IN ('running','succeeded','failed','interrupted','cancelled','skipped'))
        )
        """
    )
    op.execute("CREATE INDEX ix_job_runs_job_started ON job_runs (job_name, started_at DESC)")
    op.execute(
        """
        CREATE INDEX ix_job_runs_running ON job_runs (status) WHERE status = 'running'
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS job_runs")
    op.execute("DROP TABLE IF EXISTS job_queue")
