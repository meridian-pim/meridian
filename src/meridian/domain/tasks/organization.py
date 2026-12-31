"""个人待办归属。调用方持有事务，不修改 DAV 原文、ETag 或同步序列。"""

from __future__ import annotations

import logging
from hashlib import sha256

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
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.task_organization import ProjectFolder, TaskLink, TaskProject
from meridian.db.models.user import User
from meridian.db.types import ComponentType, SourceType

logger = logging.getLogger(__name__)


async def create_project(
    session: AsyncSession,
    user_id: int,
    name: str,
    folder_id: int | None = None,
    revision: str | None = None,
) -> TaskProject:
    """创建个人项目，同名并发请求返回冲突。"""
    if folder_id is not None or revision is not None:
        await _check_catalog(session, user_id, revision, folder_id)
    else:
        await _lock_user(session, user_id)
    name = name.strip()
    if not name or len(name) > 120 or "\x00" in name:
        raise InvalidPayloadError("项目名称无效")
    project = await session.scalar(
        insert(TaskProject)
        .values(user_id=user_id, name=name, folder_id=folder_id)
        .on_conflict_do_nothing(index_elements=["user_id", "name"])
        .returning(TaskProject)
    )
    if project is None:
        raise ConflictError("已有同名项目")
    logger.info("创建待办项目 user_id=%s project_id=%s", user_id, project.id)
    return project


def _live_tasks(user_id: int, component: str = ComponentType.VTODO) -> Select[tuple[int]]:
    return (
        select(DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavCollection.user_id == user_id,
            DavCollection.source_type == SourceType.LOCAL,
            DavCollection.deleted_at.is_(None),
            DavResource.deleted_at.is_(None),
            DavResource.component_type == component,
            DavResource.generated_kind.is_(None),
            DavResource.generated_from_id.is_(None),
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


async def project_members(
    session: AsyncSession, user_id: int, project_id: int, component: str = ComponentType.VTODO
) -> set[int]:
    """按个人项目筛选，必须先于实例分页。"""
    return set(
        await session.scalars(
            select(TaskLink.resource_id).where(
                TaskLink.user_id == user_id,
                TaskLink.project_id == project_id,
                TaskLink.resource_id.in_(_live_tasks(user_id, component)),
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
    expected_parent_id: int | str | None = "unprovided",
    expected_project_id: int | str | None = "unprovided",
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
    if expected_parent_id != "unprovided":
        # 与 membership_page 的可见边一致。已删除父项不要求调用方猜测其编号。
        previous_parent = await session.scalar(
            select(TaskLink.parent_id).where(
                TaskLink.user_id == user_id,
                TaskLink.resource_id == resource_id,
                TaskLink.parent_id.in_(_live_tasks(user_id)),
            )
        )
        if previous_parent != expected_parent_id:
            raise PreconditionFailedError("父项已变化，请刷新后重试")
    if "project_id" in changes:
        await require_project(session, user_id, changes["project_id"])
        if expected_project_id != "unprovided":
            previous = await session.scalar(
                select(TaskLink.project_id).where(
                    TaskLink.user_id == user_id, TaskLink.resource_id == resource_id
                )
            )
            if previous != expected_project_id:
                raise PreconditionFailedError("项目归属已变化")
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
        .values(
            user_id=user_id,
            resource_id=resource_id,
            project_version=int("project_id" in changes),
            **changes,
        )
        .on_conflict_do_update(
            index_elements=["resource_id"],
            set_=(
                {**changes, "project_version": TaskLink.project_version + 1}
                if "project_id" in changes
                else changes
            ),
            where=TaskLink.user_id == user_id,
        )
    )
    logger.info("调整待办归属 user_id=%s resource_id=%s", user_id, resource_id)


async def _lock_user(session: AsyncSession, uid: int, *, read: bool = False) -> None:
    # 与父子项变更使用相同的账号行锁，创建、验环、检查空目录和更新在同一事务。
    await session.execute(
        select(User.id).where(User.id == uid).with_for_update(read=read, key_share=not read)
    )


async def catalog(
    session: AsyncSession, uid: int, *, writing: bool = False
) -> tuple[str, list[ProjectFolder], list[TaskProject]]:
    """按账号串行读取一致快照。目录关系变化会使已打开的移动表单过期。"""
    await _lock_user(session, uid, read=not writing)
    folders = list(
        await session.scalars(
            select(ProjectFolder).where(ProjectFolder.user_id == uid).order_by(ProjectFolder.id)
        )
    )
    projects = list(
        await session.scalars(
            select(TaskProject).where(TaskProject.user_id == uid).order_by(TaskProject.id)
        )
    )
    snapshot = (
        uid,
        [(f.id, f.parent_id, f.name) for f in folders],
        [(p.id, p.folder_id, p.name) for p in projects],
    )
    return sha256(repr(snapshot).encode()).hexdigest(), folders, projects


async def _check_catalog(
    session: AsyncSession, uid: int, revision: str | None, parent: int | None
) -> tuple[dict[int, ProjectFolder], dict[int, TaskProject]]:
    current, folders, projects = await catalog(session, uid, writing=True)
    by_id = {f.id: f for f in folders}
    if parent is not None and parent not in by_id:
        raise NotFoundError("文件夹不存在")
    if revision != current:
        raise PreconditionFailedError("项目目录已变化，请刷新后重试")
    return by_id, {p.id: p for p in projects}


async def edit_catalog(
    session: AsyncSession,
    uid: int,
    revision: str,
    *,
    folder: bool,
    node: int | None,
    parent: int | None,
    name: str,
) -> None:
    """项目只能挂在目录或根下。迭代验证整条祖先链，目录名在同级唯一。"""
    folders, projects = await _check_catalog(session, uid, revision, parent)
    name = name.strip()
    if not name or len(name) > 120 or "\x00" in name:
        raise InvalidPayloadError("名称无效")
    if folder:
        if node is not None and node not in folders:
            raise NotFoundError("文件夹不存在")
        seen = {node}
        cursor = parent
        while cursor is not None:
            if cursor in seen:
                raise ConflictError("不能移动到自身或下级文件夹")
            seen.add(cursor)
            cursor = folders[cursor].parent_id
        if any(f.parent_id == parent and f.name == name and f.id != node for f in folders.values()):
            raise ConflictError("已有同名文件夹")
        row = folders[node] if node is not None else ProjectFolder(user_id=uid)
        row.name, row.parent_id = name, parent
        session.add(row)
    else:
        if node is None or node not in projects:
            raise NotFoundError("项目不存在")
        if any(p.id != node and p.name == name for p in projects.values()):
            raise ConflictError("已有同名项目")
        projects[node].name, projects[node].folder_id = name, parent
    await session.flush()
    logger.info("调整项目目录 user_id=%s folder=%s node=%s", uid, folder, node)


async def delete_folder(session: AsyncSession, uid: int, node: int, revision: str) -> None:
    """仅删除本人空文件夹，不移动或删除内容。"""
    folders, projects = await _check_catalog(session, uid, revision, node)
    if any(f.parent_id == node for f in folders.values()) or any(
        p.folder_id == node for p in projects.values()
    ):
        raise ConflictError("请先移出子文件夹和项目")
    await session.delete(folders[node])
    await session.flush()
    logger.info("删除空文件夹 user_id=%s folder_id=%s", uid, node)


async def require_project(session: AsyncSession, uid: int, project: int | None) -> None:
    """项目只属于本人，与日历完全独立。"""
    if (
        project is not None
        and await session.scalar(
            select(TaskProject.id).where(TaskProject.user_id == uid, TaskProject.id == project)
        )
        is None
    ):
        raise NotFoundError("项目不存在")


async def resource_project(
    session: AsyncSession, uid: int, row: DavResource
) -> tuple[int | None, str | None]:
    """只对可写本地日程和待办提供资源级项目版本。"""
    if row.source_type != SourceType.LOCAL or row.generated_kind or row.generated_from_id:
        return None, None
    link = await session.scalar(
        select(TaskLink).where(TaskLink.user_id == uid, TaskLink.resource_id == row.id)
    )
    return (
        link.project_id if link else None,
        f"{row.generation}:{row.etag}:{link.project_version if link else 0}",
    )


async def bind_resource(
    session: AsyncSession,
    uid: int,
    rid: int,
    component: str,
    project: int | None,
    *,
    revision: str | None,
    creating: bool = False,
) -> DavResource:
    """只改项目元数据。DAV 资源行锁保护删除重建和并发改挂。"""
    row = await session.scalar(
        select(DavResource)
        .where(DavResource.id == rid, DavResource.id.in_(_live_tasks(uid, component)))
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    if row is None:
        raise NotFoundError("可写资源不存在")
    _, current = await resource_project(session, uid, row)
    if not current or (not creating and revision != current):
        raise PreconditionFailedError("资源或项目归属已变化")
    await require_project(session, uid, project)
    await session.execute(
        insert(TaskLink)
        .values(user_id=uid, resource_id=rid, project_id=project, project_version=1)
        .on_conflict_do_update(
            index_elements=["resource_id"],
            set_={"project_id": project, "project_version": TaskLink.project_version + 1},
            where=TaskLink.user_id == uid,
        )
    )
    logger.info("修改资源项目 user_id=%s resource_id=%s", uid, rid)
    return row


async def membership_page(
    session: AsyncSession,
    uid: int,
    component: str,
    *,
    project: int | None,
    parent: int | None,
    resource: int | None,
    after: int | None,
    limit: int,
) -> list[dict[str, str | None]]:
    """按本地资源分页；归属筛选与隐藏已删除父项均在 LIMIT 前完成。"""
    parents = _live_tasks(uid).subquery()
    stmt = (
        select(
            DavResource.id,
            DavResource.collection_id,
            DavResource.generation,
            DavResource.etag,
            CalendarIndex.summary,
            TaskLink.project_id,
            TaskLink.project_version,
            parents.c.id,
        )
        .outerjoin(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
        .outerjoin(TaskLink, (TaskLink.resource_id == DavResource.id) & (TaskLink.user_id == uid))
        .outerjoin(parents, parents.c.id == TaskLink.parent_id)
        .where(DavResource.id.in_(_live_tasks(uid, component)))
        .order_by(DavResource.id)
        .limit(limit)
    )
    if resource is not None:
        stmt = stmt.where(DavResource.id == resource)
    if project is not None:
        stmt = stmt.where(TaskLink.project_id == project)
    if parent is not None:
        stmt = stmt.where(parents.c.id == parent)
    if after is not None:
        stmt = stmt.where(DavResource.id > after)
    result = []
    for rid, cid, generation, etag, summary, pid, version, parent_id in await session.execute(stmt):
        item = {
            "id": str(rid),
            "collection_id": str(cid),
            "summary": summary,
            "project_id": str(pid) if pid else None,
            "revision": f"{generation}:{etag}",
            "project_revision": f"{generation}:{etag}:{version or 0}",
        }
        if component == ComponentType.VTODO:
            item["parent_id"] = str(parent_id) if parent_id else None
        result.append(item)
    return result
