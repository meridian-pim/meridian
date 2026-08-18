"""运行时配置快照。

本模块是**显式模块列表**：import 它即登记全部描述符。不要在别处扫盘。
"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.log_settings import LoggingSettings
from meridian.core.settings_registry import REGISTRY, SettingValues
from meridian.dav.settings import AuthSettings, DavSettings
from meridian.db.settings import DbSettings
from meridian.domain.app_settings.platform import (
    SecuritySettings,
    ServerSettings,
    WidgetSettings,
)
from meridian.domain.collections.settings import CollectionSettings
from meridian.domain.contacts.settings import ContactSettings
from meridian.domain.events.settings import OccurrenceSettings
from meridian.domain.highlights.settings import HighlightsSettings
from meridian.domain.maintenance.settings import RetentionSettings
from meridian.domain.users.settings import UserSettings
from meridian.jobs.settings import JobSettings, SchedulerSettings
from meridian.mcp.settings import McpSettings
from meridian.sync.settings import SyncSettings

# ``domain/app_settings/runtime.py`` 导入 ``meridian.dav.settings``、
# ``meridian.jobs.settings``、``meridian.db.settings``、``meridian.core.log_settings``
# 是刻意打破常规层方向的例外：这里是中央组合点。
# 那些 ``settings.py`` 都是只依赖 ``core`` 的叶子。


@dataclass(frozen=True, slots=True)
class RuntimeSettings:
    auth: AuthSettings
    collections: CollectionSettings
    contacts: ContactSettings
    dav: DavSettings
    db: DbSettings
    highlights: HighlightsSettings
    jobs: JobSettings
    logging: LoggingSettings
    mcp: McpSettings
    occurrence: OccurrenceSettings
    retention: RetentionSettings
    scheduler: SchedulerSettings
    security: SecuritySettings
    server: ServerSettings
    sync: SyncSettings
    users: UserSettings
    widget: WidgetSettings

    @classmethod
    def from_values(cls, values: SettingValues) -> RuntimeSettings:
        return cls(
            auth=AuthSettings.from_values(values),
            collections=CollectionSettings.from_values(values),
            contacts=ContactSettings.from_values(values),
            dav=DavSettings.from_values(values),
            db=DbSettings.from_values(values),
            highlights=HighlightsSettings.from_values(values),
            jobs=JobSettings.from_values(values),
            logging=LoggingSettings.from_values(values),
            mcp=McpSettings.from_values(values),
            occurrence=OccurrenceSettings.from_values(values),
            retention=RetentionSettings.from_values(values),
            scheduler=SchedulerSettings.from_values(values),
            security=SecuritySettings.from_values(values),
            server=ServerSettings.from_values(values),
            sync=SyncSettings.from_values(values),
            users=UserSettings.from_values(values),
            widget=WidgetSettings.from_values(values),
        )

    @classmethod
    def defaults(cls) -> RuntimeSettings:
        """未连库时的快照（测试、CLI 无库路径、启动期数据库不可用时的兜底）。"""
        return cls.from_values(REGISTRY.merge({}))
