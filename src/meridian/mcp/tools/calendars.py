"""Calendar 工具：``calendar_list``。"""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer

from meridian.domain.collections.service import CollectionService
from meridian.mcp.context import current_principal, mcp_session
from meridian.mcp.errors import wrap_domain
from meridian.mcp.serialize import calendar_summary


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="calendar_list",
        description=(
            "列出当前用户的全部日历（含 local / external / generated）。"
            "返回 id、名称、颜色、source_type、writable。"
            "写事件前先看 writable=true 的日历；只读日历写入会失败。"
        ),
    )
    async def calendar_list() -> dict[str, Any]:
        principal = current_principal()
        try:
            async with mcp_session() as session:
                rows = await CollectionService().list_calendars(session, principal.user_id)
                return {"calendars": [calendar_summary(row) for row in rows]}
        except Exception as exc:
            wrap_domain(exc)
