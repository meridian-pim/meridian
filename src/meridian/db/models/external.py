"""external_sources / external_collections。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from meridian.db.models.collection import DavCollection
    from meridian.db.models.user import User


class ExternalSource(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "external_sources"
    __table_args__ = (
        CheckConstraint(
            "conflict_policy IN ('skip', 'overwrite', 'duplicate')",
            name="conflict_policy",
        ),
        Index(
            "ix_external_sources_target_collection_id",
            "target_collection_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str | None] = mapped_column(Text)
    encrypted_credentials: Mapped[bytes | None] = mapped_column(LargeBinary)
    encrypted_url: Mapped[bytes | None] = mapped_column(LargeBinary)
    target_collection_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id")
    )
    conflict_policy: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'skip'")
    )
    remote_etag: Mapped[str | None] = mapped_column(Text)
    remote_last_modified: Mapped[str | None] = mapped_column(Text)
    sync_interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("3600")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    user: Mapped[User] = relationship()
    collections: Mapped[list[ExternalCollection]] = relationship(back_populates="source")


class ExternalSyncRun(Base):
    """一次外部源同步的结果。按源 + 间隔持续增长，由 cleanup 按保留天数裁剪。"""

    __tablename__ = "external_sync_runs"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'failure', 'incomplete')",
            name="outcome",
        ),
        Index("ix_external_sync_runs_source_started", "source_id", "started_at", "id"),
        Index("ix_external_sync_runs_started_at", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("external_sources.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    deleted_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(Text)

    source: Mapped[ExternalSource] = relationship()


class ExternalCollection(TimestampMixin, Base):
    __tablename__ = "external_collections"
    __table_args__ = (Index("uq_external_collections", "source_id", "remote_href", unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("external_sources.id", ondelete="CASCADE"), nullable=False
    )
    remote_href: Mapped[str] = mapped_column(Text, nullable=False)
    remote_display_name: Mapped[str | None] = mapped_column(Text)
    remote_sync_token: Mapped[str | None] = mapped_column(Text)
    remote_ctag: Mapped[str | None] = mapped_column(Text)
    local_collection_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    source: Mapped[ExternalSource] = relationship(back_populates="collections")
    local_collection: Mapped[DavCollection | None] = relationship()
