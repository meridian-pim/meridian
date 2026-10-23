"""注册全部 MCP 工具。各模块只改自己的文件，避免并行冲突。"""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer


def register_all(server: MCPServer[Any]) -> None:
    from meridian.mcp.tools import calendars, comments, contacts, events, misc, overlay, todos

    calendars.register(server)
    events.register(server)
    todos.register(server)
    contacts.register(server)
    comments.register(server)
    misc.register(server)
    overlay.register(server)
