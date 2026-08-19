"""dav_client_stats：按 User-Agent 聚合的 DAV 访问计数（始终开启）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base


class DavClientStats(Base):
    """进程内批量刷入。主键是截断后的 User-Agent；超基数行并入 ``[other]``。"""

    __tablename__ = "dav_client_stats"
    __table_args__ = (Index("ix_dav_client_stats_last_seen", "last_seen_at", "user_agent"),)

    user_agent: Mapped[str] = mapped_column(Text, primary_key=True)
    request_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
