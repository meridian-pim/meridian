"""插件 id / 任务名 / MCP 工具名 / search·live kind。"""

from __future__ import annotations

from meridian.plugins.manifest import PLUGIN_ID_RE

PLUGIN_JOB_PREFIX = "plugin."
PLUGIN_MCP_PREFIX = "plugin_"
PLUGIN_KIND_PREFIX = "plugin_"


def plugin_id_from_job_name(name: str) -> str | None:
    """``plugin.<id>.<job>`` → id；否则 None。"""
    parts = name.split(".")
    if len(parts) >= 3 and parts[0] == "plugin":
        return parts[1]
    return None


def plugin_kind_prefix(plugin_id: str) -> str:
    """``plugin_<id>_``，search / live kind 必须挂在此后。"""
    return f"{PLUGIN_KIND_PREFIX}{plugin_id}_"


def plugin_kind_rest(kind: str, plugin_id: str) -> str | None:
    """若 ``kind`` 属于该插件则返回前缀后的后缀，否则 None。"""
    prefix = plugin_kind_prefix(plugin_id)
    if not kind.startswith(prefix):
        return None
    rest = kind[len(prefix) :]
    return rest or None


def is_plugin_kind_for(kind: str, plugin_id: str) -> bool:
    """``plugin_<id>_<rest>``，rest 与插件 id 同一套 ``^[a-z][a-z0-9_]*$``。"""
    rest = plugin_kind_rest(kind, plugin_id)
    return rest is not None and PLUGIN_ID_RE.fullmatch(rest) is not None


def mcp_tool_name(plugin_id: str, raw: str) -> str:
    prefix = f"{PLUGIN_MCP_PREFIX}{plugin_id}_"
    if raw.startswith(prefix):
        return raw
    if raw.startswith(PLUGIN_MCP_PREFIX):
        return raw
    return f"{prefix}{raw}"
