"""mcp_tokens。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ARRAY, BigInteger, Boolean, DateTime, ForeignKey, Integer, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base

if TYPE_CHECKING:
    from meridian.db.models.user import User


class McpToken(Base):
    __tablename__ = "mcp_tokens"
    scopes: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    scope_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    show_original: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="mcp_tokens")


class McpPolicyVersion(Base):
    """按全局、插件和插件用户记录授权变化代次，由数据库触发器推进。"""

    __tablename__ = "mcp_policy_versions"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[int] = mapped_column(BigInteger)
