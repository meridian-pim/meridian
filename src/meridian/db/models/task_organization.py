"""独立于 DAV 内容的个人项目及待办归属。"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base


class TaskProject(Base):
    """个人项目，在用户内按名称唯一。"""

    __tablename__ = "task_projects"
    __table_args__ = (UniqueConstraint("user_id", "name"), UniqueConstraint("user_id", "id"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)


class TaskLink(Base):
    """单父项和单项目相互独立，硬删除父项时仅解除父子关系。"""

    __tablename__ = "task_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "project_id"], ["task_projects.user_id", "task_projects.id"]
        ),
        CheckConstraint("resource_id <> parent_id", name="distinct_parent"),
        Index("ix_task_links_user_project", "user_id", "project_id"),
        Index("ix_task_links_parent", "parent_id"),
    )

    resource_id: Mapped[int] = mapped_column(
        ForeignKey("dav_resources.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[int | None] = mapped_column(BigInteger)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("dav_resources.id", ondelete="SET NULL")
    )
