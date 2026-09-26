"""retention.* 运行时配置。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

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


def _validate_tombstone_vs_journal(values: Mapping[str, SettingValue]) -> None:
    tombstone = values.get("retention.tombstone_days")
    journal = values.get("retention.sync_journal_days")
    if isinstance(tombstone, bool) or isinstance(journal, bool):
        return
    if isinstance(tombstone, int) and isinstance(journal, int) and tombstone < journal:
        raise InvalidSettingError(
            "retention.tombstone_days 必须 ≥ retention.sync_journal_days，"
            "否则会出现「客户端还在问、日志已经没了」的空档"
        )


DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="retention.sync_journal_days",
        type=SettingType.INT,
        default=90,
        minimum=1,
        maximum=36500,
        on_change=OnChange.RUN_CLEANUP,
        description="同步日志保留天数",
        notes="改后需跑清理才会真正删行",
    ),
    SettingDescriptor(
        key="retention.tombstone_days",
        type=SettingType.INT,
        default=90,
        minimum=1,
        maximum=36500,
        on_change=OnChange.RUN_CLEANUP,
        description="墓碑记录保留天数",
        notes="必须 ≥ sync_journal_days，否则会出现「客户端还在问、日志已经没了」的空档",
    ),
    SettingDescriptor(
        key="retention.audit_log_days",
        type=SettingType.INT,
        default=180,
        minimum=1,
        maximum=36500,
        on_change=OnChange.RUN_CLEANUP,
        description="审计日志保留天数",
        notes="改后需跑清理才会真正删行",
    ),
    SettingDescriptor(
        key="retention.error_log_days",
        type=SettingType.INT,
        default=90,
        minimum=1,
        maximum=36500,
        on_change=OnChange.RUN_CLEANUP,
        description="进程错误日志保留天数",
        notes="改后需跑清理才会真正删行。见 ADR 0016",
    ),
    SettingDescriptor(
        key="retention.version_count",
        type=SettingType.INT,
        default=0,
        minimum=0,
        maximum=1000000,
        on_change=OnChange.RUN_CLEANUP,
        description="每个资源保留的历史版本数",
        notes="0 = 不限。改后需跑清理才会真正删行",
    ),
)


@dataclass(frozen=True, slots=True)
class RetentionSettings:
    sync_journal_days: int
    tombstone_days: int
    audit_log_days: int
    error_log_days: int
    version_count: int

    @classmethod
    def from_values(cls, values: SettingValues) -> RetentionSettings:
        return cls(
            sync_journal_days=values.integer("retention.sync_journal_days"),
            tombstone_days=values.integer("retention.tombstone_days"),
            audit_log_days=values.integer("retention.audit_log_days"),
            error_log_days=values.integer("retention.error_log_days"),
            version_count=values.integer("retention.version_count"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)

register_cross_validator(_validate_tombstone_vs_journal)
