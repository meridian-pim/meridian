"""独立的资源评论 sidecar 模型。"""

from __future__ import annotations

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class ResourceComment(TimestampMixin, Base):
    """关联一个协议资源或只读日历 overlay-add 项的 Markdown 评论。"""

    __tablename__ = "resource_comments"
    __table_args__ = (
        CheckConstraint("(resource_id IS NULL) <> (overlay_id IS NULL)", name="one_target"),
        Index("ix_resource_comments_resource_time", "resource_id", "created_at", "id"),
        Index("ix_resource_comments_overlay_time", "overlay_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dav_resources.id", ondelete="CASCADE")
    )
    overlay_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("calendar_overlays.id", ondelete="CASCADE")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
