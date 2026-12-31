"""ORM 模型导出。Alembic 与 repository 从此处一次性导入，保证 metadata 完整。"""

from meridian.db.models.app_settings import AppSetting
from meridian.db.models.audit import AuditLog
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import (
    ContactAddress,
    ContactDate,
    ContactEmail,
    ContactIndex,
    ContactPhone,
)
from meridian.db.models.dav_client_stats import DavClientStats
from meridian.db.models.dav_request_log import DavRequestLog
from meridian.db.models.error_log import ErrorLog
from meridian.db.models.external import ExternalCollection, ExternalSource, ExternalSyncRun
from meridian.db.models.idempotency import IdempotencyKey
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.plugin_storage import PluginStorage, UserPluginRunState, UserPluginStorage
from meridian.db.models.reminder_notification import ReminderNotification, ReminderProviderDelivery
from meridian.db.models.resource import DavResource
from meridian.db.models.resource_comment import ResourceComment
from meridian.db.models.sync import CollectionChange
from meridian.db.models.tag import ResourceTag, Tag
from meridian.db.models.task_organization import ProjectFolder, TaskLink, TaskProject
from meridian.db.models.task_sort_preset import TaskSortPreset
from meridian.db.models.time_record import TimeRecord, TimerOperation
from meridian.db.models.user import DavCredential, User
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.db.models.user_reminder_setting import UserReminderSetting
from meridian.db.models.version import ResourceVersion
from meridian.db.models.widget_token import WidgetToken

__all__ = [
    "AppSetting",
    "AuditLog",
    "CalendarIndex",
    "CalendarOccurrence",
    "CalendarOverlay",
    "CollectionChange",
    "ContactAddress",
    "ContactDate",
    "ContactEmail",
    "ContactIndex",
    "ContactPhone",
    "DavClientStats",
    "DavCollection",
    "DavCredential",
    "DavRequestLog",
    "DavResource",
    "ErrorLog",
    "ExternalCollection",
    "ExternalSource",
    "ExternalSyncRun",
    "IdempotencyKey",
    "JobQueueItem",
    "JobRun",
    "McpToken",
    "PluginApiToken",
    "PluginStorage",
    "ProjectFolder",
    "ReminderNotification",
    "ReminderProviderDelivery",
    "ResourceComment",
    "ResourceTag",
    "ResourceVersion",
    "Tag",
    "TaskLink",
    "TaskProject",
    "TaskSortPreset",
    "TimeRecord",
    "TimerOperation",
    "User",
    "UserPluginRunState",
    "UserPluginSetting",
    "UserPluginStorage",
    "UserReminderSetting",
    "WidgetToken",
]
