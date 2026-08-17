"""sync.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="sync.default_interval_seconds",
        type=SettingType.INT,
        default=3600,
        minimum=60,
        maximum=604800,
        description="新建外部源的默认同步间隔（秒）",
        notes="只影响**新**建外部源；已有源看 ``external_sources.sync_interval_seconds``",
    ),
    SettingDescriptor(
        key="sync.max_failures",
        type=SettingType.INT,
        default=10,
        minimum=1,
        maximum=1000,
        description="外部源连续失败多少次后停止同步",
        notes="已停的源不会因改此项自动恢复",
    ),
)


@dataclass(frozen=True, slots=True)
class SyncSettings:
    default_interval_seconds: int
    max_failures: int

    @classmethod
    def from_values(cls, values: SettingValues) -> SyncSettings:
        return cls(
            default_interval_seconds=values.integer("sync.default_interval_seconds"),
            max_failures=values.integer("sync.max_failures"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
