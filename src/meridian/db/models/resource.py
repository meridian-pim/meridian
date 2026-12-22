"""dav_resources —— raw_data 是唯一权威数据。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from meridian.db.models.collection import DavCollection
    from meridian.db.models.external import ExternalSource


class DavResource(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "dav_resources"
    __table_args__ = (
        Index("uq_dav_resources_href", "collection_id", "href", unique=True),
        Index(
            "uq_dav_resources_uid",
            "collection_id",
            "uid",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND uid IS NOT NULL"),
        ),
        Index(
            "ix_dav_resources_live",
            "collection_id",
            "component_type",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_dav_resources_generated_from",
            "generated_from_id",
            postgresql_where=text("generated_from_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id"), nullable=False
    )
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    href: Mapped[str] = mapped_column(Text, nullable=False)
    uid: Mapped[str | None] = mapped_column(Text)
    component_type: Mapped[str] = mapped_column(Text, nullable=False)
    raw_data: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    etag: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'local'"))
    external_source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("external_sources.id")
    )
    external_href: Mapped[str | None] = mapped_column(Text)
    external_etag: Mapped[str | None] = mapped_column(Text)
    generated_from_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id")
    )
    generated_kind: Mapped[str | None] = mapped_column(Text)

    collection: Mapped[DavCollection] = relationship(back_populates="resources")
    external_source: Mapped[ExternalSource | None] = relationship()
