"""job_queue / job_runs。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class JobQueueItem(TimestampMixin, Base):
    """队列中的一条任务；类名刻意不用 JobQueue，以免和表/队列概念混淆。"""

    __tablename__ = "job_queue"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending','waiting','running','done','failed','cancelled')",
            name="state",
        ),
        Index(
            "uq_job_queue_dedupe_active",
            "dedupe_key",
            unique=True,
            postgresql_where=text(
                "dedupe_key IS NOT NULL AND state IN ('pending', 'waiting', 'running')"
            ),
        ),
        Index(
            "uq_job_queue_after_dependency",
            "after_queue_id",
            "job_name",
            unique=True,
            postgresql_where=text("after_queue_id IS NOT NULL"),
        ),
        Index(
            "ix_job_queue_claim",
            "state",
            text("priority DESC"),
            "run_after",
            "id",
            postgresql_where=text("state = 'pending'"),
        ),
        Index(
            "ix_job_queue_waiting",
            "state",
            text("priority DESC"),
            "run_after",
            "id",
            postgresql_where=text("state = 'waiting'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_name: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    after_queue_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("job_queue.id", ondelete="SET NULL")
    )
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("3"))
    locked_by: Mapped[str | None] = mapped_column(Text)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waiting_reason: Mapped[str | None] = mapped_column(Text)
    waiting_key: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    enqueued_by: Mapped[str | None] = mapped_column(Text)


class JobRun(Base):
    __tablename__ = "job_runs"
    __table_args__ = (
        CheckConstraint(
            "trigger IN ('cron','manual','on_change','hook','retry','startup','after')",
            name="trigger",
        ),
        CheckConstraint(
            "status IN ('running','succeeded','failed','interrupted','cancelled','skipped')",
            name="status",
        ),
        Index("ix_job_runs_job_started", "job_name", text("started_at DESC")),
        Index(
            "ix_job_runs_running",
            "status",
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_name: Mapped[str] = mapped_column(Text, nullable=False)
    queue_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("job_queue.id", ondelete="SET NULL")
    )
    trigger: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    progress: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    checkpoint: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    stats: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    worker_id: Mapped[str | None] = mapped_column(Text)
