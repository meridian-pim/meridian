"""提醒 outbox 与逐提供商投递状态。"""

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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base


class ReminderNotification(Base):
    """按用户与来源幂等保存一条已渲染提醒。"""

    __tablename__ = "reminder_notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "event_key", name="uq_reminder_notifications_event"),
        Index("ix_reminder_notifications_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_key: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    tag: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    deliveries: Mapped[list[ReminderProviderDelivery]] = relationship(
        back_populates="notification", cascade="all, delete-orphan"
    )


class ReminderProviderDelivery(Base):
    """一条提醒到一个提供商的可重试投递任务。"""

    __tablename__ = "reminder_provider_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "notification_id",
            "provider_id",
            name="uq_reminder_provider_deliveries_notification_provider",
        ),
        Index(
            "ix_reminder_provider_deliveries_pending",
            "status",
            "next_attempt_at",
            "locked_at",
        ),
        Index("ix_reminder_provider_deliveries_notification", "notification_id"),
        CheckConstraint("status IN ('pending', 'sent', 'skipped')", name="status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    notification_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reminder_notifications.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_id: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    notification: Mapped[ReminderNotification] = relationship(back_populates="deliveries")
