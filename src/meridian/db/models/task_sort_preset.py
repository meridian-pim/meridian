"""task_sort_presets —— 账号级待办排序预设。"""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin


class TaskSortPreset(TimestampMixin, Base):
    __tablename__ = "task_sort_presets"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_task_sort_presets_user_id_name"),
        Index(
            "uq_task_sort_presets_user_default",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    keys: Mapped[list[dict[str, str]]] = mapped_column(JSONB, nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
