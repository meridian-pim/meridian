"""mcp.* 运行时配置。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from meridian.core.errors import InvalidSettingError
from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValue,
    SettingValues,
    register,
    register_cross_validator,
)

if TYPE_CHECKING:
    from meridian.domain.app_settings.runtime import RuntimeSettings

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="mcp.enabled",
        type=SettingType.BOOL,
        default=True,
        description="是否启用 MCP",
        notes="下一请求即开关（关则 /mcp 返回 404，而非 403）。鉴权走 mcp_tokens，见 ADR 0008",
    ),
    SettingDescriptor(
        key="mcp.write_enabled",
        type=SettingType.BOOL,
        default=True,
        description="是否允许 MCP 工具写入",
        notes="下一请求即开关。总开关是 mcp.enabled",
    ),
    SettingDescriptor(
        key="mcp.overlay_tools_enabled",
        type=SettingType.BOOL,
        default=True,
        description="是否对覆盖后 MCP 令牌暴露 overlay_* 工具",
        notes="下一请求即开关。关则 tools/list 不含这些工具。写入仍受 mcp.write_enabled 约束",
    ),
    SettingDescriptor(
        key="mcp.default_limit",
        type=SettingType.INT,
        default=50,
        minimum=1,
        maximum=1000,
        description="MCP 工具默认返回条数",
        notes="未传 limit 时使用。必须 ≤ mcp.max_limit",
    ),
    SettingDescriptor(
        key="mcp.max_limit",
        type=SettingType.INT,
        default=200,
        minimum=1,
        maximum=1000,
        description="MCP 工具单次返回条数上限",
        notes="超过则钳制到本值，防止把整库拖进 Agent context。必须 ≥ mcp.default_limit",
    ),
    SettingDescriptor(
        key="mcp.rate_limit_per_minute",
        type=SettingType.INT,
        default=300,
        minimum=1,
        maximum=100000,
        on_change=OnChange.RESET_RATE_LIMITER,
        description="每个 MCP token / IP 每分钟请求上限",
        notes="下一请求读到新阈值。--apply 会重置本进程限流器",
    ),
    SettingDescriptor(
        key="mcp.allowed_hosts",
        type=SettingType.STR,
        default="",
        description="MCP Streamable HTTP 允许的 Host 头（逗号分隔）",
        notes="空则关闭 DNS rebinding 校验（反代场景）。非空时填 host 或 host:port glob，如 example.test,example.test:*",
    ),
    SettingDescriptor(
        key="mcp.allowed_origins",
        type=SettingType.STR,
        default="",
        description="MCP Streamable HTTP 允许的 Origin 头（逗号分隔）",
        notes="空则关闭 Origin 校验。非空时与 allowed_hosts 一起交给 SDK TransportSecuritySettings",
    ),
)


def _validate_limits(values: Mapping[str, SettingValue]) -> None:
    default = values.get("mcp.default_limit")
    maximum = values.get("mcp.max_limit")
    if isinstance(default, bool) or isinstance(maximum, bool):
        return
    if isinstance(default, int) and isinstance(maximum, int) and default > maximum:
        raise InvalidSettingError("mcp.default_limit 必须 ≤ mcp.max_limit")


@dataclass(frozen=True, slots=True)
class McpSettings:
    enabled: bool
    write_enabled: bool
    overlay_tools_enabled: bool
    default_limit: int
    max_limit: int
    rate_limit_per_minute: int
    allowed_hosts: str
    allowed_origins: str

    @classmethod
    def from_values(cls, values: SettingValues) -> McpSettings:
        return cls(
            enabled=values.boolean("mcp.enabled"),
            write_enabled=values.boolean("mcp.write_enabled"),
            overlay_tools_enabled=values.boolean("mcp.overlay_tools_enabled"),
            default_limit=values.integer("mcp.default_limit"),
            max_limit=values.integer("mcp.max_limit"),
            rate_limit_per_minute=values.integer("mcp.rate_limit_per_minute"),
            allowed_hosts=values.text("mcp.allowed_hosts"),
            allowed_origins=values.text("mcp.allowed_origins"),
        )


def effective_mcp_enabled(runtime: RuntimeSettings) -> bool:
    """是否对外提供 MCP。只看注册表 ``mcp.enabled``（ADR 0008）。"""
    return bool(runtime.mcp.enabled)


for _descriptor in DESCRIPTORS:
    register(_descriptor)
register_cross_validator(_validate_limits)
