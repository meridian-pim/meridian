"""logging.* 运行时配置（热重载级别与格式、错误日志入库阈值）。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="logging.level",
        type=SettingType.STR,
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        on_change=OnChange.RECONFIGURE_LOGGING,
        description="进程日志级别",
        notes="启动时先用 env 的 LOG_LEVEL；快照加载后以及 --apply 会热重配 structlog",
    ),
    SettingDescriptor(
        key="logging.format",
        type=SettingType.STR,
        default="json",
        choices=("json", "console"),
        on_change=OnChange.RECONFIGURE_LOGGING,
        description="日志格式（json 或 console）",
        notes="启动时先用 env 的 LOG_FORMAT；快照加载后以及 --apply 会热重配 structlog",
    ),
    SettingDescriptor(
        key="logging.error_log_level",
        type=SettingType.STR,
        default="ERROR",
        choices=_LOG_LEVELS,
        on_change=OnChange.RECONFIGURE_LOGGING,
        description="写入 error_log 表的最低等级",
        notes="只影响入库阈值，不影响 stdout。默认只收 ERROR 及以上。见 ADR 0016",
    ),
)


@dataclass(frozen=True, slots=True)
class LoggingSettings:
    level: str
    format: str
    error_log_level: str

    @classmethod
    def from_values(cls, values: SettingValues) -> LoggingSettings:
        return cls(
            level=values.text("logging.level"),
            format=values.text("logging.format"),
            error_log_level=values.text("logging.error_log_level"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
