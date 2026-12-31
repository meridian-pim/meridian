"""独立于 DAV 内容的个人项目及待办归属。"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base


class ProjectFolder(Base):
    """仅容纳本账号目录和项目，不直接持有业务记录。"""

    __tablename__ = "project_folders"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "parent_id"], ["project_folders.user_id", "project_folders.id"]
        ),
        CheckConstraint("id <> parent_id", name="distinct_parent"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(BigInteger)


class TaskProject(Base):
    """个人项目，在用户内按名称唯一。"""

    __tablename__ = "task_projects"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "folder_id"],
            ["project_folders.user_id", "project_folders.id"],
            name="fk_task_projects_folder",
        ),
    )
    folder_id: Mapped[int | None] = mapped_column(BigInteger)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)


class TaskLink(Base):
    """日程和待办共用单项目关联，只有待办允许父项，硬删除父项时仅解除父子关系。"""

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
    project_version: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
