"""本地日程和待办的项目、目录、父子关系。旧 DAV 工具的投影保持不变。"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.idempotency.service import IdempotencyService
from meridian.domain.tasks import organization
from meridian.domain.tasks.schemas import TaskFields
from meridian.domain.tasks.write import TaskWriteService
from meridian.mcp.context import current_runtime, mcp_write_meta
from meridian.mcp.limits import clamp_limit
from meridian.mcp.tools._business import number, optional_id, snapshot, transaction


async def _catalog(session: Any, uid: int) -> dict[str, Any]:
    revision, folders, projects = await organization.catalog(session, uid)
    return {
        **snapshot(),
        "revision": revision,
        "folders": [
            {
                "id": str(f.id),
                "name": f.name,
                "parent_id": str(f.parent_id) if f.parent_id else None,
            }
            for f in folders
        ],
        "projects": [
            {
                "id": str(p.id),
                "name": p.name,
                "folder_id": str(p.folder_id) if p.folder_id else None,
            }
            for p in projects
        ],
    }


async def _members(
    session: Any,
    uid: int,
    component: str,
    *,
    resource_id: str | None = None,
    project_id: str | None = None,
    parent_id: str | None = None,
    after: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    cap = clamp_limit(limit, current_runtime())
    rows = await organization.membership_page(
        session,
        uid,
        component,
        resource=optional_id(resource_id),
        project=optional_id(project_id),
        parent=optional_id(parent_id),
        after=optional_id(after),
        limit=cap + 1,
    )
    return {
        **snapshot(),
        "component": component,
        "source": "local",
        "project_filter": project_id,
        "items": rows[:cap],
        "next_after": rows[cap - 1]["id"] if len(rows) > cap else None,
    }


async def _bind(
    component: str, resource_id: str, project_id: str | None, project_revision: str
) -> dict[str, Any]:
    async with transaction() as (session, uid):
        await organization.bind_resource(
            session,
            uid,
            number(resource_id),
            component,
            optional_id(project_id),
            revision=project_revision,
        )
        return await _members(session, uid, component, resource_id=resource_id)


def register(server: MCPServer[Any]) -> None:
    """注册目录与本地资源的关系工具。"""

    @server.tool(
        name="project_tree",
        description="完整项目树，文件夹按 parent_id、项目按 folder_id 连接，null 为根。",
    )
    async def project_tree() -> dict[str, Any]:
        async with transaction() as (session, uid):
            return await _catalog(session, uid)

    @server.tool(
        name="project_save",
        description="用 project_tree 的 revision 创建或改名移动。node_id=null 新建，folder_id=null 放在根。",
    )
    async def project_save(
        kind: Literal["folder", "project"],
        node_id: str | None,
        folder_id: str | None,
        name: str,
        revision: str,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            parent = optional_id(folder_id)
            if kind == "project" and node_id is None:
                await organization.create_project(session, uid, name, parent, revision)
            else:
                await organization.edit_catalog(
                    session,
                    uid,
                    revision,
                    folder=kind == "folder",
                    node=optional_id(node_id),
                    parent=parent,
                    name=name,
                )
            return await _catalog(session, uid)

    @server.tool(
        name="event_projects",
        description="按项目或资源编号查本地日程归属，按资源分页，非重复实例。",
    )
    async def event_projects(
        project_id: str | None = None,
        resource_id: str | None = None,
        after: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            return await _members(
                session,
                uid,
                "VEVENT",
                project_id=project_id,
                resource_id=resource_id,
                after=after,
                limit=limit,
            )

    @server.tool(
        name="todo_tree",
        description="本地待办归属。按项目、资源或直接父项过滤。用 next_after 翻页。",
    )
    async def todo_tree(
        project_id: str | None = None,
        resource_id: str | None = None,
        parent_id: str | None = None,
        after: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            return await _members(
                session,
                uid,
                "VTODO",
                project_id=project_id,
                resource_id=resource_id,
                parent_id=parent_id,
                after=after,
                limit=limit,
            )

    @server.tool(
        name="event_bind_project",
        description="用 event_projects 的 project_revision 修改日程归属，null 解除。",
    )
    async def event_bind_project(
        resource_id: str, project_id: str | None, project_revision: str
    ) -> dict[str, Any]:
        return await _bind("VEVENT", resource_id, project_id, project_revision)

    @server.tool(
        name="todo_bind_project",
        description="用 todo_tree 的 project_revision 修改待办归属，null 解除。",
    )
    async def todo_bind_project(
        resource_id: str, project_id: str | None, project_revision: str
    ) -> dict[str, Any]:
        return await _bind("VTODO", resource_id, project_id, project_revision)

    @server.tool(
        name="subtask_set",
        description="用 todo_tree 的 revision 和原父项 expected_parent_id 改挂；parent_id=null 解除，新父项需 parent_revision。",
    )
    async def subtask_set(
        resource_id: str,
        revision: str,
        expected_parent_id: str | None,
        parent_id: str | None,
        parent_revision: str | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            await organization.organize_task(
                session,
                uid,
                number(resource_id),
                {"parent_id": optional_id(parent_id)},
                revision=revision,
                parent_revision=parent_revision,
                expected_parent_id=optional_id(expected_parent_id),
            )
            return await _members(session, uid, "VTODO", resource_id=resource_id)

    @server.tool(
        name="subtask_create",
        description="在父项所在本地日历新建子待办。使用一次性 client_token，重复请求报冲突。",
    )
    async def subtask_create(
        parent_id: str, parent_revision: str, summary: str, client_token: str
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            if not summary.strip() or any(c in summary for c in "\r\n\x00"):
                raise InvalidPayloadError("标题无效")
            await IdempotencyService().reserve_once(
                session, user_id=uid, scope="mcp_subtask", client_token=client_token
            )
            parents = (await _members(session, uid, "VTODO", resource_id=parent_id))["items"]
            if not parents:
                raise NotFoundError("本地待办不存在")
            result = await TaskWriteService(current_runtime()).create(
                session,
                uid,
                number(parents[0]["collection_id"]),
                TaskFields(summary=summary),
                mcp_write_meta(),
            )
            await organization.organize_task(
                session,
                uid,
                result.resource_id,
                {"parent_id": number(parent_id)},
                revision=None,
                parent_revision=parent_revision,
            )
            return await _members(session, uid, "VTODO", resource_id=str(result.resource_id))
