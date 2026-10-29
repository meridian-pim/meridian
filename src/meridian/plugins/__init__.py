"""插件运行时：启动加载，Context 只收集登记。装配见后续批次。"""

from __future__ import annotations

from meridian.domain.reminders.registry import (
    ReminderMessage,
    ReminderProvider,
    ReminderProviderContext,
    ReminderProviderSender,
    ReminderType,
    ReminderVariable,
)
from meridian.plugins.context import PluginContext, PluginRegistry
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import (
    get_loaded_plugins,
    load_plugins,
    reset_loaded_plugins,
)
from meridian.plugins.manifest import PLUGIN_ID_RE, PluginInfo, PluginOrigin
from meridian.plugins.sdk import PluginHost, plugin_collection_slug, plugin_host

__all__ = [
    "PLUGIN_ID_RE",
    "PluginContext",
    "PluginHost",
    "PluginInfo",
    "PluginLoadError",
    "PluginOrigin",
    "PluginRegistry",
    "ReminderMessage",
    "ReminderProvider",
    "ReminderProviderContext",
    "ReminderProviderSender",
    "ReminderType",
    "ReminderVariable",
    "get_loaded_plugins",
    "load_plugins",
    "plugin_collection_slug",
    "plugin_host",
    "reset_loaded_plugins",
]
