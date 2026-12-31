"""Calendar 工具：``calendar_list``。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server import MCPServer
from pydantic import Field

from meridian.domain.collections.service import CollectionService
from meridian.mcp.context import apply_overlay_view, current_principal, current_runtime, mcp_session
from meridian.mcp.errors import wrap_domain
from meridian.mcp.limits import clamp_limit
from meridian.mcp.serialize import calendar_summary


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="calendar_list",
        description=(
            "列出当前用户的全部日历（含 local / external / generated）。"
            "返回 id、名称、颜色、source_type、writable。"
            "覆盖后令牌对只读日历也会报 writable=true（经覆盖层）；"
            "原文令牌仍对 source_type!=local 报 writable=false。"
        ),
    )
    async def calendar_list() -> dict[str, Any]:
        return await _calendars()


async def _calendars(
    fields: tuple[str, ...] | None = None, limit: int | None = None
) -> dict[str, Any]:
    principal = current_principal()
    try:
        async with mcp_session() as session:
            rows = await CollectionService().list_calendars(session, principal.user_id)
            summaries = [
                calendar_summary(row, overlay_view=apply_overlay_view()) for row in rows[:limit]
            ]
            if fields is not None:
                summaries = [{key: item[key] for key in fields} for item in summaries]
            return {"calendars": summaries}
    except Exception as exc:
        wrap_domain(exc)


def calendar_projection(fields: tuple[str, ...]) -> Callable[..., Awaitable[dict[str, Any]]]:
    """由宿主生成受限工具，投影列在装配时固定。"""

    async def project(
        limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        return await _calendars(fields, clamp_limit(limit, current_runtime()))

    return project
