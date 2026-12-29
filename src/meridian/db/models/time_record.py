"""time_records —— WebUI 工时 sidecar，不进 raw_data。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class TimeRecord(TimestampMixin, Base):
    __tablename__ = "time_records"
    __table_args__ = (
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
