"""contact_index 及多值子表。"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base

_CONTACT_SEARCH_SQL = """
setweight(to_tsvector('simple', coalesce(display_name, '')), 'A') ||
setweight(to_tsvector('simple', coalesce(organization, '')), 'B') ||
setweight(to_tsvector('simple', coalesce(nickname, '')), 'B') ||
setweight(to_tsvector('simple', coalesce(notes, '')), 'C')
"""


class ContactIndex(Base):
    __tablename__ = "contact_index"
    __table_args__ = (
        Index("ix_contact_index_search", "search_vector", postgresql_using="gin"),
        Index(
            "ix_contact_index_name",
            "display_name",
            postgresql_using="gin",
            postgresql_ops={"display_name": "gin_trgm_ops"},
        ),
        Index("ix_contact_index_custom", "custom_fields", postgresql_using="gin"),
        Index("ix_contact_index_sort", "collection_id", "sort_name"),
    )

    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), primary_key=True
    )
    collection_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_collections.id"), nullable=False
    )
    display_name: Mapped[str | None] = mapped_column(Text)
    sort_name: Mapped[str | None] = mapped_column(Text)
    family_name: Mapped[str | None] = mapped_column(Text)
    given_name: Mapped[str | None] = mapped_column(Text)
    additional_name: Mapped[str | None] = mapped_column(Text)
    name_prefix: Mapped[str | None] = mapped_column(Text)
    name_suffix: Mapped[str | None] = mapped_column(Text)
    nickname: Mapped[str | None] = mapped_column(Text)
    organization: Mapped[str | None] = mapped_column(Text)
    job_title: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    has_photo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    photo_hash: Mapped[str | None] = mapped_column(Text)
    custom_fields: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed(_CONTACT_SEARCH_SQL, persisted=True)
    )


class ContactEmail(Base):
    __tablename__ = "contact_emails"
    __table_args__ = (Index("ix_contact_emails_value", text("lower(value)")),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), nullable=False
    )
    value: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    is_preferred: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))


class ContactPhone(Base):
    __tablename__ = "contact_phones"
    __table_args__ = (
        Index(
            "ix_contact_phones_digits",
            "value_digits",
            postgresql_using="gin",
            postgresql_ops={"value_digits": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), nullable=False
    )
    value: Mapped[str] = mapped_column(Text, nullable=False)
    value_digits: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    is_preferred: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))


class ContactAddress(Base):
    __tablename__ = "contact_addresses"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str | None] = mapped_column(Text)
    street: Mapped[str | None] = mapped_column(Text)
    locality: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    formatted: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))


class ContactDate(Base):
    __tablename__ = "contact_dates"
    __table_args__ = (Index("ix_contact_dates_md", "month", "day"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    day: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
