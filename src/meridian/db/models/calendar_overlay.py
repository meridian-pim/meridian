"""calendar_overlays —— 只读日历覆盖层 sidecar，不进 raw_data。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class CalendarOverlay(TimestampMixin, Base):
    __tablename__ = "calendar_overlays"
    __table_args__ = (Index("ix_calendar_overlays_collection", "user_id", "collection_id", "uid"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    collection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id", ondelete="CASCADE"), nullable=False
    )
    uid: Mapped[str] = mapped_column(Text, nullable=False)
    resource_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    recurrence_id: Mapped[str | None] = mapped_column(Text)
    range_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    patch: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    overlay_rev: Mapped[int] = mapped_column(BigInteger, nullable=False)
