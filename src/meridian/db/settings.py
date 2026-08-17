"""db.* 运行时配置。

本模块只依赖 ``core.settings_registry``，禁止 import ``meridian.db.session``
或 models，以免与 ``session → Settings`` 形成环。
"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

_DB_NOTES = "改连接池必须重启进程；用 meridian restart（Stage 3）或 supervisor。"

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="db.pool_size",
        type=SettingType.INT,
        default=5,
        minimum=1,
        maximum=100,
        restart_required=True,
        description="SQLAlchemy 连接池大小",
        notes=_DB_NOTES,
    ),
    SettingDescriptor(
        key="db.max_overflow",
        type=SettingType.INT,
        default=5,
        minimum=0,
        maximum=100,
        restart_required=True,
        description="连接池最大溢出连接数",
        notes=_DB_NOTES,
    ),
    SettingDescriptor(
        key="db.echo",
        type=SettingType.BOOL,
        default=False,
        restart_required=True,
        description="是否把 SQLAlchemy SQL 打到日志",
        notes=_DB_NOTES,
    ),
)


@dataclass(frozen=True, slots=True)
class DbSettings:
    pool_size: int
    max_overflow: int
    echo: bool

    @classmethod
    def from_values(cls, values: SettingValues) -> DbSettings:
        return cls(
            pool_size=values.integer("db.pool_size"),
            max_overflow=values.integer("db.max_overflow"),
            echo=values.boolean("db.echo"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
