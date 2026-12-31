"""time_records —— WebUI 工时 sidecar，不进 raw_data。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class TimeRecord(TimestampMixin, Base):
    __tablename__ = "time_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "project_id"],
            ["task_projects.user_id", "task_projects.id"],
            name="fk_time_records_project",
        ),
        Index("ix_time_records_project", "user_id", "project_id"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="range"),
        CheckConstraint("NOT paused OR ended_at IS NOT NULL", name="pause_end"),
        Index("ix_time_records_user_started", "user_id", "started_at", "id"),
        Index(
            "ix_time_records_running",
            "user_id",
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(
            "ix_time_records_linked",
            "linked_resource_id",
            postgresql_where=text("linked_resource_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    project_id: Mapped[int | None] = mapped_column(BigInteger)
    project_version: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    timer_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    linked_resource_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="SET NULL")
    )
    linked_component_type: Mapped[str | None] = mapped_column(Text)
    linked_summary: Mapped[str | None] = mapped_column(Text)
    # ponytail: 起表快照，不是实时查 calendar_index。重复事件要再存 recurrence_id 才能对上实例。
    planned_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # longer / shorter：展示极性；null = 中性。倒计时目标用绝对结束时间，利多端对齐。
    goal_polarity: Mapped[str | None] = mapped_column(Text)
    target_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    overrun_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimerOperation(Base):
    """保留设备原始结果及一次性人工裁决。工时或令牌被移除后仍保留来源、冲突和重试凭证。"""

    __tablename__ = "timer_operations"
    __table_args__ = (
        UniqueConstraint("user_id", "plugin_id", "op_id", "device_id", "fingerprint"),
        CheckConstraint(
            "reason IS NOT NULL OR (mapping_key IS NOT NULL AND resource_id IS NOT NULL "
            "AND record_id IS NOT NULL AND record_version IS NOT NULL AND version IS NOT NULL)",
            name="result",
        ),
        CheckConstraint(
            "(decision IS NULL AND resolved_at IS NULL AND applied_order IS NULL) OR "
            "(reason IS NOT NULL AND decision IS NOT NULL AND resolved_at IS NOT NULL AND ("
            "(decision = 'keep' AND applied_order IS NULL) OR "
            "(decision = 'apply' AND applied_order IS NOT NULL AND record_id IS NOT NULL "
            "AND record_version IS NOT NULL AND version IS NOT NULL)))",
            name="decision",
        ),
        Index(
            "ix_timer_operations_effective",
            "user_id",
            text("COALESCE(applied_order, id)"),
            postgresql_where=text("reason IS NULL OR applied_order IS NOT NULL"),
        ),
        Index(
            "ix_timer_operations_review",
            "user_id",
            "id",
            postgresql_where=text("reason IS NOT NULL AND decision IS NULL"),
        ),
        Index(
            "uq_timer_operations_original",
            "user_id",
            "plugin_id",
            "op_id",
            unique=True,
            postgresql_where=text("reason IS DISTINCT FROM 'op_id_reused'"),
        ),
        Index("ix_timer_operations_head", "user_id", "id", postgresql_where=text("reason IS NULL")),
        Index(
            "ix_timer_operations_pending",
            "user_id",
            "plugin_id",
            "device_id",
            "id",
            postgresql_where=text("reason IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plugin_id: Mapped[str] = mapped_column(Text)
    device_id: Mapped[int] = mapped_column(BigInteger)
    op_id: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(Text)
    link_id: Mapped[str] = mapped_column(Text)
    intent: Mapped[dict[str, object]] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)
    mapping_key: Mapped[str | None] = mapped_column(Text)
    resource_id: Mapped[int | None] = mapped_column(BigInteger)
    record_id: Mapped[int | None] = mapped_column(BigInteger)
    record_version: Mapped[int | None] = mapped_column(BigInteger)
    version: Mapped[int | None] = mapped_column(BigInteger)
    decision: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_order: Mapped[int | None] = mapped_column(BigInteger)
