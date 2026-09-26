"""error_log：进程错误日志（阈值等级以上；见 ADR 0016）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base


class ErrorLog(Base):
    """达到 ``logging.error_log_level`` 的 structlog 事件。不替代 job_runs.error。"""

    __tablename__ = "error_log"
    __table_args__ = (
        Index("ix_error_log_created_at", text("created_at DESC")),
        Index("ix_error_log_source_created", "source", text("created_at DESC")),
        Index(
            "ix_error_log_plugin_created",
            "plugin_id",
            text("created_at DESC"),
            postgresql_where=text("plugin_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    level: Mapped[str] = mapped_column(Text, nullable=False)
    logger_name: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    event: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    message: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    source: Mapped[str] = mapped_column(Text, nullable=False)
    plugin_id: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)
    job_name: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[int | None] = mapped_column(BigInteger)
    fields: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
