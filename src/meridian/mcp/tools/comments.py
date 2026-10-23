"""资源评论 MCP 工具。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Literal, cast

from mcp.server import MCPServer

from meridian.core.errors import InvalidPayloadError
from meridian.db.models.resource_comment import ResourceComment
from meridian.domain.resources.comments import ResourceCommentService
from meridian.mcp.context import current_principal, current_runtime, mcp_session
from meridian.mcp.errors import wrap_domain

_TARGET_TYPES = frozenset({"event", "task", "contact"})


def _comment_body(row: ResourceComment) -> dict[str, Any]:
    """按 REST 评论响应格式序列化评论。"""
    return {
        "id": row.id,
        "body": row.body,
        "created_at": _timestamp(row.created_at),
        "updated_at": _timestamp(row.updated_at),
    }


def _timestamp(value: datetime) -> str:
    """将评论时间转换为 ISO 8601 字符串。"""
    return value.isoformat()


def _target_type(value: str) -> Literal["event", "task", "contact"]:
    """验证并窄化评论目标类型。"""
    if value not in _TARGET_TYPES:
        raise InvalidPayloadError("target_type 必须是 event / task / contact")
    return cast(Literal["event", "task", "contact"], value)


async def _invoke[ResultT](action: Callable[[], Awaitable[ResultT]]) -> ResultT:
    """将领域异常转换为 MCP 工具错误。"""
    try:
        return await action()
    except Exception as exc:
        wrap_domain(exc)


def register(server: MCPServer[Any]) -> None:
    """注册评论列表、新增、编辑与删除工具。"""

    @server.tool(
        name="comment_list",
        description=(
            "按创建时间列出 event、task 或 contact 目标的评论。target_ref 支持资源数字 ID、"
            "uid:资源 UID；只读日历 overlay-add 使用 uid:UID。重复事件的整个系列共用评论。"
        ),
    )
    async def comment_list(target_type: str, target_ref: str) -> dict[str, Any]:
        """列出指定资源的评论。"""

        async def action() -> dict[str, Any]:
            principal = current_principal()
            async with mcp_session() as session:
                rows = await ResourceCommentService(current_runtime()).list_for_target(
                    session, principal.user_id, _target_type(target_type), target_ref
                )
                return {"items": [_comment_body(row) for row in rows]}

        return await _invoke(action)

    @server.tool(
        name="comment_create",
        description="为 event、task 或 contact 目标新增评论；body 是与 REST 相同的 Markdown 字符串。",
    )
    async def comment_create(target_type: str, target_ref: str, body: str) -> dict[str, Any]:
        """为指定资源新增一条 Markdown 评论。"""

        async def action() -> dict[str, Any]:
            principal = current_principal()
            async with mcp_session() as session:
                row = await ResourceCommentService(current_runtime()).create(
                    session, principal.user_id, _target_type(target_type), target_ref, body
                )
                return _comment_body(row)

        return await _invoke(action)

    @server.tool(
        name="comment_update",
        description="更新指定目标下的评论正文；body 是 Markdown 字符串。",
    )
    async def comment_update(
        target_type: str, target_ref: str, comment_id: int, body: str
    ) -> dict[str, Any]:
        """更新指定资源下的一条评论。"""

        async def action() -> dict[str, Any]:
            if comment_id <= 0:
                raise InvalidPayloadError("非法评论 ID", comment_id=comment_id)
            principal = current_principal()
            async with mcp_session() as session:
                row = await ResourceCommentService(current_runtime()).update(
                    session,
                    principal.user_id,
                    _target_type(target_type),
                    target_ref,
                    comment_id,
                    body,
                )
                return _comment_body(row)

        return await _invoke(action)

    @server.tool(
        name="comment_delete",
        description="删除指定目标下的一条评论。",
    )
    async def comment_delete(target_type: str, target_ref: str, comment_id: int) -> dict[str, Any]:
        """删除指定资源下的一条评论。"""

        async def action() -> dict[str, Any]:
            if comment_id <= 0:
                raise InvalidPayloadError("非法评论 ID", comment_id=comment_id)
            principal = current_principal()
            async with mcp_session() as session:
                await ResourceCommentService(current_runtime()).delete(
                    session,
                    principal.user_id,
                    _target_type(target_type),
                    target_ref,
                    comment_id,
                )
                return {"deleted": True, "id": comment_id}

        return await _invoke(action)
