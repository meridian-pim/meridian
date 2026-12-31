"""users / dav_credentials。"""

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
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from meridian.db.models.collection import DavCollection
    from meridian.db.models.mcp_token import McpToken
    from meridian.db.models.plugin_api_token import PluginApiToken
    from meridian.db.models.widget_token import WidgetToken


class User(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_username",
            text("lower(username)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "calendar_overlap_mode IN ('overlay', 'separate', 'readable')",
            name="ck_users_calendar_overlap_mode",
        ),
        CheckConstraint(
            "locale_preference IN ('auto', 'zh-CN', 'en-US')",
            name="ck_users_locale_preference",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    default_tzid: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'UTC'"))
    week_start: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    calendar_overlap_mode: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="overlay",
        server_default=text("'overlay'"),
    )
    locale_preference: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="auto",
        server_default=text("'auto'"),
    )
    time_reminder_lead_minutes: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("10")
    )
    session_epoch: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    sync_settings: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    highlight_settings: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )

    dav_credentials: Mapped[list[DavCredential]] = relationship(back_populates="user")
    collections: Mapped[list[DavCollection]] = relationship(back_populates="user")
    mcp_tokens: Mapped[list[McpToken]] = relationship(back_populates="user")
    plugin_api_tokens: Mapped[list[PluginApiToken]] = relationship(back_populates="user")
    widget_tokens: Mapped[list[WidgetToken]] = relationship(back_populates="user")


class DavCredential(Base):
    __tablename__ = "dav_credentials"
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    show_original: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="dav_credentials")


import meridian.db.models.mcp_token as _mcp_token_model  # noqa: E402, F401
import meridian.db.models.widget_token as _widget_token_model  # noqa: E402, F401
