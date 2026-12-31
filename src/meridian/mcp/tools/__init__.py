"""注册全部 MCP 工具。各模块只改自己的文件，避免并行冲突。"""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer


def register_all(server: MCPServer[Any]) -> None:
    from meridian.mcp.tools import (
        business,
        calendars,
        comments,
        contacts,
        events,
        misc,
        overlay,
        personal,
        projects,
        time_records,
        todos,
    )

    calendars.register(server)
    events.register(server)
    todos.register(server)
    contacts.register(server)
    comments.register(server)
    misc.register(server)
    overlay.register(server)
    projects.register(server)
    time_records.register(server)
    business.register(server)
    personal.register(server)
