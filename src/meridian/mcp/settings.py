"""mcp.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from meridian.core.config import Settings
from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

if TYPE_CHECKING:
    from meridian.domain.app_settings.runtime import RuntimeSettings

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="mcp.enabled",
        type=SettingType.BOOL,
        default=True,
        description="是否启用 MCP 路由",
        notes="空 MCP_SECRET 在消费时仍强制关闭（effective_mcp_enabled）；属启动期安全不变量",
    ),
    SettingDescriptor(
        key="mcp.write_enabled",
        type=SettingType.BOOL,
        default=True,
        description="是否允许 MCP 工具写入",
        notes="MCP_SECRET 留在 env（空密钥必须关路由，属启动期安全不变量）",
    ),
)


@dataclass(frozen=True, slots=True)
class McpSettings:
    enabled: bool
    write_enabled: bool

    @classmethod
    def from_values(cls, values: SettingValues) -> McpSettings:
        return cls(
            enabled=values.boolean("mcp.enabled"),
            write_enabled=values.boolean("mcp.write_enabled"),
        )


def effective_mcp_enabled(settings: Settings, runtime: RuntimeSettings) -> bool:
    """注册表开关与密钥合取：空 MCP_SECRET 时即使 mcp.enabled 为真也关闭。"""
    return bool(runtime.mcp.enabled and settings.mcp_secret_configured())


for _descriptor in DESCRIPTORS:
    register(_descriptor)
