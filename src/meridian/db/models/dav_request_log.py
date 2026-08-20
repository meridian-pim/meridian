"""dav_request_log：DAV 调试请求日志。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base


class DavRequestLog(Base):
    """仅在 ``dav.debug_log`` 开启时由中间件追加。不含 Authorization / Cookie。"""

    __tablename__ = "dav_request_log"
    __table_args__ = (
        Index("ix_dav_request_log_created_at", "created_at"),
        Index("ix_dav_request_log_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    depth: Mapped[str | None] = mapped_column(Text)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    request_body: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    response_body: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
