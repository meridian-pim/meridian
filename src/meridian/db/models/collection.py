"""dav_collections。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, SoftDeleteMixin, TimestampMixin
from meridian.db.types import CollectionType, SourceType

if TYPE_CHECKING:
    from meridian.db.models.resource import DavResource
    from meridian.db.models.user import User


class DavCollection(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "dav_collections"
    __table_args__ = (
        CheckConstraint("type IN ('calendar', 'addressbook')", name="dav_collections_type"),
        CheckConstraint(
            "source_type IN ('local', 'external', 'generated')",
            name="dav_collections_source_type",
        ),
        Index(
            "uq_dav_collections_slug",
            "user_id",
            "type",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    source_type: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'local'"))
    supported_components: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        nullable=False,
        server_default=text("'{VEVENT,VTODO}'"),
    )
    calendar_timezone: Mapped[str | None] = mapped_column(Text)
    sync_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    min_valid_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))

    user: Mapped[User] = relationship(back_populates="collections")
    resources: Mapped[list[DavResource]] = relationship(back_populates="collection")

    @property
    def is_writable(self) -> bool:
        return self.source_type == SourceType.LOCAL

    @property
    def collection_type(self) -> CollectionType:
        return CollectionType(self.type)
