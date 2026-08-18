"""MCP 条数钳制。"""

from __future__ import annotations

from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.mcp.serialize import clamp_limit as _clamp


def clamp_limit(limit: int | None, runtime: RuntimeSettings) -> int:
    return _clamp(limit, default=runtime.mcp.default_limit, maximum=runtime.mcp.max_limit)
