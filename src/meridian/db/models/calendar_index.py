"""calendar_index / calendar_occurrences。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import TSTZRANGE, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base

_SEARCH_VECTOR_SQL = """
setweight(to_tsvector('simple', coalesce(summary, '')), 'A') ||
setweight(to_tsvector('simple', coalesce(location, '')), 'B') ||
setweight(to_tsvector('simple', coalesce(description, '')), 'C')
"""


class CalendarIndex(Base):
    __tablename__ = "calendar_index"
    __table_args__ = (
        Index("ix_calendar_index_range", "collection_id", "dtstart_utc", "dtend_utc"),
        Index("ix_calendar_index_due", "collection_id", "due_utc"),
        Index("ix_calendar_index_search", "search_vector", postgresql_using="gin"),
        Index(
            "ix_calendar_index_summary",
            "summary",
            postgresql_using="gin",
            postgresql_ops={"summary": "gin_trgm_ops"},
        ),
    )

    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), primary_key=True
    )
    collection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id"), nullable=False
    )
    component_type: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    time_type: Mapped[str] = mapped_column(Text, nullable=False)
    tzid: Mapped[str | None] = mapped_column(Text)
    dtstart_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dtend_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dtstart_local: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    dtend_local: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    is_all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    due_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    percent_complete: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int | None] = mapped_column(SmallInteger)
    classification: Mapped[str | None] = mapped_column(Text)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    recurrence_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    has_alarms: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed(_SEARCH_VECTOR_SQL, persisted=True)
    )


class CalendarOccurrence(Base):
    __tablename__ = "calendar_occurrences"
    __table_args__ = (
        Index("uq_calendar_occurrences", "resource_id", "instance_start", unique=True),
        Index(
            "ix_calendar_occurrences_overlap",
            "collection_id",
            "instance_range",
            postgresql_using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), nullable=False
    )
    collection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id"), nullable=False
    )
    recurrence_id: Mapped[str | None] = mapped_column(Text)
    instance_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    instance_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    instance_start_local: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    is_exception: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    is_cancelled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    instance_range: Mapped[str] = mapped_column(
        TSTZRANGE,
        Computed("tstzrange(instance_start, instance_end, '[)')", persisted=True),
    )
