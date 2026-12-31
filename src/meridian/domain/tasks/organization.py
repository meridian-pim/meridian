"""个人待办归属。调用方持有事务，不修改 DAV 原文、ETag 或同步序列。"""

from __future__ import annotations

import logging

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PreconditionFailedError,
    PreconditionRequiredError,
)
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.task_organization import TaskLink, TaskProject
from meridian.db.models.user import User
from meridian.db.types import ComponentType, SourceType

logger = logging.getLogger(__name__)


async def create_project(session: AsyncSession, user_id: int, name: str) -> TaskProject:
    """创建个人项目，同名并发请求返回冲突。"""
    name = name.strip()
    if not name or len(name) > 120 or "\x00" in name:
        raise InvalidPayloadError("项目名称无效")
    project = await session.scalar(
        insert(TaskProject)
        .values(user_id=user_id, name=name)
        .on_conflict_do_nothing(index_elements=["user_id", "name"])
        .returning(TaskProject)
    )
    if project is None:
        raise ConflictError("已有同名项目")
    logger.info("创建待办项目 user_id=%s project_id=%s", user_id, project.id)
    return project


def _live_tasks(user_id: int) -> Select[tuple[int]]:
    return (
        select(DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavCollection.user_id == user_id,
            DavCollection.source_type == SourceType.LOCAL,
            DavCollection.deleted_at.is_(None),
            DavResource.deleted_at.is_(None),
            DavResource.component_type == ComponentType.VTODO,
        )
    )


async def list_organization(
    session: AsyncSession, user_id: int
) -> tuple[list[TaskProject], list[tuple[int, int | None, int | None]]]:
    """隐藏回收站中的边，恢复父项时重新可见。"""
    projects = await session.scalars(
        select(TaskProject).where(TaskProject.user_id == user_id).order_by(TaskProject.id)
    )
    parents = _live_tasks(user_id).subquery()
    rows = await session.execute(
        select(TaskLink.resource_id, TaskLink.project_id, parents.c.id)
        .outerjoin(parents, parents.c.id == TaskLink.parent_id)
        .where(TaskLink.user_id == user_id, TaskLink.resource_id.in_(_live_tasks(user_id)))
    )
    return list(projects), [(rid, pid, parent) for rid, pid, parent in rows]


async def project_members(session: AsyncSession, user_id: int, project_id: int) -> set[int]:
    """按个人项目筛选，必须先于实例分页。"""
    return set(
        await session.scalars(
            select(TaskLink.resource_id).where(
                TaskLink.user_id == user_id,
                TaskLink.project_id == project_id,
                TaskLink.resource_id.in_(_live_tasks(user_id)),
            )
        )
    )


async def organize_task(
    session: AsyncSession,
    user_id: int,
    resource_id: int,
    changes: dict[str, int | None],
    *,
    revision: str | None,
    parent_revision: str | None,
) -> None:
    """修改明确指定的字段，空值解除归属。按账号串行检查并写入，防止并发互挂。"""
    if not changes or changes.keys() - {"parent_id", "project_id"}:
        raise InvalidPayloadError("请指定待办归属")
    await session.scalar(select(User.id).where(User.id == user_id).with_for_update(key_share=True))
    parent = changes.get("parent_id")
    targets = {resource_id}
    if parent is not None:
        targets.add(parent)
    found = await session.execute(
        _live_tasks(user_id)
        .add_columns(DavResource.generation, DavResource.etag)
        .where(DavResource.id.in_(targets))
        .order_by(DavResource.id)
        .with_for_update(of=DavResource)
    )
    revisions = {rid: f"{generation}:{etag}" for rid, generation, etag in found}
    if set(revisions) != targets:
        raise NotFoundError("本地待办不存在")
    # 同 href 重建可保留同样的原文和 ETag。只有本事务新建的子项无需传自身版本。
    if parent is not None and not parent_revision:
        raise PreconditionRequiredError("请提供父项版本")
    if (revision is not None and revision != revisions[resource_id]) or (
        parent is not None and parent_revision != revisions[parent]
    ):
        raise PreconditionFailedError("待办已变化，请刷新后重试")
    project = changes.get("project_id")
    if (
        project is not None
        and await session.scalar(
            select(TaskProject.id).where(TaskProject.user_id == user_id, TaskProject.id == project)
        )
        is None
    ):
        raise NotFoundError("项目不存在")
    if parent is not None:
        # 包含暂时进回收站的祖先，避免恢复后成环。
        edges = await session.execute(
            select(TaskLink.resource_id, TaskLink.parent_id).where(
                TaskLink.user_id == user_id, TaskLink.parent_id.is_not(None)
            )
        )
        parents = dict(edges.tuples().all())
        seen = {resource_id}
        while parent is not None:
            if parent in seen:
                raise ConflictError("待办不能归入自身或其子项")
            seen.add(parent)
            parent = parents.get(parent)
    await session.execute(
        insert(TaskLink)
        .values(user_id=user_id, resource_id=resource_id, **changes)
        .on_conflict_do_update(
            index_elements=["resource_id"], set_=changes, where=TaskLink.user_id == user_id
        )
    )
    logger.info("调整待办归属 user_id=%s resource_id=%s", user_id, resource_id)
