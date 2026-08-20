"""sync.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    OnChange,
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
    SettingDescriptor(
        key="sync.request_timeout_seconds",
        type=SettingType.INT,
        default=30,
        minimum=1,
        maximum=300,
        on_change=OnChange.NONE,
        description="远端 CalDAV 请求超时（秒）",
    ),
    SettingDescriptor(
        key="sync.multiget_batch_size",
        type=SettingType.INT,
        default=50,
        minimum=1,
        maximum=500,
        on_change=OnChange.NONE,
        description="calendar-multiget 每批 href 数",
    ),
    SettingDescriptor(
        key="sync.max_resources_per_run",
        type=SettingType.INT,
        default=500,
        minimum=1,
        maximum=100000,
        on_change=OnChange.NONE,
        description="单轮同步最多处理的资源数",
    ),
    SettingDescriptor(
        key="sync.max_bytes_per_run",
        type=SettingType.INT,
        default=10485760,
        minimum=1024,
        maximum=1073741824,
        on_change=OnChange.NONE,
        description="单轮同步最多拉取的字节数",
    ),
    SettingDescriptor(
        key="sync.backoff_max_seconds",
        type=SettingType.INT,
        default=86400,
        minimum=60,
        maximum=604800,
        on_change=OnChange.NONE,
        description="连续失败后同步间隔上限（秒）",
    ),
    SettingDescriptor(
        key="sync.startup_stagger_seconds",
        type=SettingType.INT,
        default=300,
        minimum=0,
        maximum=3600,
        on_change=OnChange.NONE,
        description="启动后错开首次入队的最大秒数",
    ),
    SettingDescriptor(
        key="sync.run_history_retention_days",
        type=SettingType.INT,
        default=90,
        minimum=1,
        maximum=3650,
        on_change=OnChange.RUN_CLEANUP,
        description="外部同步运行历史保留天数",
        notes="由每日 cleanup 任务删除更早的记录。--apply 会立即入队清理",
    ),
)


@dataclass(frozen=True, slots=True)
class SyncSettings:
    default_interval_seconds: int
    max_failures: int
    request_timeout_seconds: int
    multiget_batch_size: int
    max_resources_per_run: int
    max_bytes_per_run: int
    backoff_max_seconds: int
    startup_stagger_seconds: int
    run_history_retention_days: int

    @classmethod
    def from_values(cls, values: SettingValues) -> SyncSettings:
        return cls(
            default_interval_seconds=values.integer("sync.default_interval_seconds"),
            max_failures=values.integer("sync.max_failures"),
            request_timeout_seconds=values.integer("sync.request_timeout_seconds"),
            multiget_batch_size=values.integer("sync.multiget_batch_size"),
            max_resources_per_run=values.integer("sync.max_resources_per_run"),
            max_bytes_per_run=values.integer("sync.max_bytes_per_run"),
            backoff_max_seconds=values.integer("sync.backoff_max_seconds"),
            startup_stagger_seconds=values.integer("sync.startup_stagger_seconds"),
            run_history_retention_days=values.integer("sync.run_history_retention_days"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
