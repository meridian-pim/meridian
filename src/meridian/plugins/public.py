"""同进程插件 SDK v1 的公共导入入口，不授予插件进程隔离能力。"""

from __future__ import annotations

from meridian.api.deps import ApiPluginPrincipal, ApiSession, require_plugin_scope
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.core.job_registry import JobDescriptor
from meridian.core.live import subscribe, unsubscribe
from meridian.core.logging import get_logger
from meridian.core.settings_registry import OnChange, SettingDescriptor, SettingType
from meridian.domain.events.schemas import EventFields, PartialEventFields
from meridian.domain.reminders.registry import ReminderProviderContext, registered_reminder_types
from meridian.domain.tasks.schemas import UNSET, PartialTaskFields, TaskFields
from meridian.jobs.context import JobContext
from meridian.plugins.context import PluginContext
from meridian.plugins.sdk import PluginHost, PluginOccurrenceView, PluginUserContext, plugin_host
from meridian.plugins.sync_items import (
    read_sync_item,
    registered_sync_items,
    registered_sync_items_for_user,
)

__all__ = [
    "UNSET",
    "ApiPluginPrincipal",
    "ApiSession",
    "EventFields",
    "InvalidPayloadError",
    "JobContext",
    "JobDescriptor",
    "OnChange",
    "PartialEventFields",
    "PartialTaskFields",
    "PluginContext",
    "PluginHost",
    "PluginOccurrenceView",
    "PluginUserContext",
    "ReminderProviderContext",
    "SettingDescriptor",
    "SettingType",
    "TaskFields",
    "get_clock",
    "get_logger",
    "plugin_host",
    "read_sync_item",
    "registered_reminder_types",
    "registered_sync_items",
    "registered_sync_items_for_user",
    "require_plugin_scope",
    "subscribe",
    "unsubscribe",
]
