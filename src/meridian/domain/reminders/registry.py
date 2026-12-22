"""提醒类型与提供商的可扩展注册表。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.domain.reminders.templates import validate_template

if TYPE_CHECKING:
    from meridian.db.models.reminder_notification import ReminderNotification
    from meridian.domain.app_settings.runtime import RuntimeSettings

DIRECT_REMINDER_TYPE = "plugin_direct"
DIRECT_PLUGIN_PREFIX = f"{DIRECT_REMINDER_TYPE}:"


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderVariable:
    """提醒模板可用的变量说明。"""

    name: str
    description: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderType:
    """已登记的提醒类型及其默认模板。"""

    id: str
    name: str
    description: str
    variables: tuple[ReminderVariable, ...]
    title_template: str
    body_template: str
    owner_plugin_id: str | None = None
    enabled_by_default: bool = True
    provider_ids_by_default: tuple[str, ...] = ("browser",)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderMessage:
    """已渲染并准备投递的提醒内容。"""

    id: str
    type: str
    title: str
    body: str
    tag: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderProviderContext:
    """提醒提供商发送单条通知时可访问的上下文。"""

    session: AsyncSession
    user_id: int
    message: ReminderMessage
    runtime: RuntimeSettings
    notification: ReminderNotification


ReminderProviderSender = Callable[[ReminderProviderContext], Awaitable[None]]


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderProvider:
    """已登记的提醒提供商。"""

    id: str
    name: str
    description: str
    sender: ReminderProviderSender
    owner_plugin_id: str | None = None
    enabled_by_default: bool = False


_BUILTIN_TYPES = (
    ReminderType(
        id="work_soon",
        name="工时即将结束",
        description="计时记录接近计划结束时间时发送。",
        variables=(
            ReminderVariable(name="description", description="工时记录描述。"),
            ReminderVariable(name="end_at", description="按用户时区格式化的计划结束时间。"),
            ReminderVariable(name="lead_minutes", description="提前提醒分钟数。"),
        ),
        title_template="工时即将结束",
        body_template="{{ description or '当前工时' }} 将于 {{ end_at }} 结束（还有 {{ lead_minutes }} 分钟）。",
    ),
    ReminderType(
        id="work_overrun",
        name="工时超时",
        description="计时记录超过计划结束时间时发送。",
        variables=(
            ReminderVariable(name="description", description="工时记录描述。"),
            ReminderVariable(name="end_at", description="按用户时区格式化的计划结束时间。"),
            ReminderVariable(name="overrun_minutes", description="超过计划结束时间的分钟数。"),
        ),
        title_template="工时已超时",
        body_template="{{ description or '当前工时' }} 已超过计划结束时间 {{ end_at }}。",
    ),
    ReminderType(
        id="event_alarm",
        name="日历事件提醒",
        description="VEVENT 的 DISPLAY VALARM 触发时发送。",
        variables=(
            ReminderVariable(name="summary", description="事件标题。"),
            ReminderVariable(name="description", description="事件说明。"),
            ReminderVariable(name="location", description="事件地点。"),
            ReminderVariable(name="start_at", description="事件实例开始时间。"),
            ReminderVariable(name="end_at", description="事件实例结束时间。"),
            ReminderVariable(name="trigger_at", description="闹钟触发时间。"),
            ReminderVariable(name="alarm_description", description="VALARM 的说明。"),
            ReminderVariable(name="recurrence_id", description="重复事件实例标识。"),
        ),
        title_template="{{ summary or '日历事件' }}",
        body_template="日历事件提醒：{{ summary or '日历事件' }}",
    ),
    ReminderType(
        id="task_alarm",
        name="待办提醒",
        description="VTODO 的 DISPLAY VALARM 触发时发送。",
        variables=(
            ReminderVariable(name="summary", description="待办标题。"),
            ReminderVariable(name="description", description="待办说明。"),
            ReminderVariable(name="location", description="待办地点。"),
            ReminderVariable(name="start_at", description="待办实例开始时间。"),
            ReminderVariable(name="end_at", description="待办实例结束时间。"),
            ReminderVariable(name="trigger_at", description="闹钟触发时间。"),
            ReminderVariable(name="alarm_description", description="VALARM 的说明。"),
            ReminderVariable(name="recurrence_id", description="重复待办实例标识。"),
        ),
        title_template="{{ summary or '待办事项' }}",
        body_template="待办提醒：{{ summary or '待办事项' }}",
    ),
)


async def _send_browser(context: ReminderProviderContext) -> None:
    """把通知载荷发布到该用户已连接的 SSE 客户端。"""
    from meridian.core.live import publish_notifications

    publish_notifications(
        context.user_id,
        [
            {
                "id": context.message.id,
                "type": context.message.type,
                "title": context.message.title,
                "body": context.message.body,
                "tag": context.message.tag,
            }
        ],
    )


_BUILTIN_PROVIDERS = (
    ReminderProvider(
        id="browser",
        name="浏览器提醒",
        description="发送到当前已打开 Meridian 的浏览器。",
        sender=_send_browser,
        enabled_by_default=True,
    ),
)


def builtin_reminder_types() -> tuple[ReminderType, ...]:
    """返回宿主内置提醒类型。"""
    return _BUILTIN_TYPES


def builtin_reminder_providers() -> tuple[ReminderProvider, ...]:
    """返回宿主内置提醒提供商。"""
    return _BUILTIN_PROVIDERS


def validate_reminder_type(reminder_type: ReminderType) -> None:
    """校验提醒类型 id、变量和默认模板。"""
    import re

    if re.fullmatch(r"[a-z][a-z0-9_]*", reminder_type.id) is None:
        raise ValueError("提醒类型 id 必须匹配 ^[a-z][a-z0-9_]*$")
    if not reminder_type.name.strip() or len(reminder_type.name) > 120:
        raise ValueError("提醒类型名称必须为 1 到 120 个字符")
    if len(reminder_type.description) > 500:
        raise ValueError("提醒类型说明不能超过 500 个字符")
    variable_names = [item.name for item in reminder_type.variables]
    if len(variable_names) > 100:
        raise ValueError("提醒类型最多声明 100 个模板变量")
    if len(variable_names) != len(set(variable_names)):
        raise ValueError("提醒类型不能重复声明模板变量")
    for variable in reminder_type.variables:
        if re.fullmatch(r"[a-z][a-z0-9_]*", variable.name) is None:
            raise ValueError(f"非法提醒模板变量名：{variable.name}")
        if not isinstance(variable.description, str) or len(variable.description) > 500:
            raise ValueError(f"提醒模板变量 {variable.name} 的说明不能超过 500 个字符")
    for template in (reminder_type.title_template, reminder_type.body_template):
        validate_template(template, allowed_variables=variable_names)


def validate_reminder_provider(provider: ReminderProvider) -> None:
    """校验提醒提供商 id、描述和发送回调。"""
    import re

    if re.fullmatch(r"[a-z][a-z0-9_]*", provider.id) is None:
        raise ValueError("提醒提供商 id 必须匹配 ^[a-z][a-z0-9_]*$")
    if not provider.name.strip() or len(provider.name) > 120:
        raise ValueError("提醒提供商名称必须为 1 到 120 个字符")
    if len(provider.description) > 500:
        raise ValueError("提醒提供商说明不能超过 500 个字符")
    if not callable(provider.sender):
        raise ValueError("提醒提供商 sender 必须可调用")


def registered_reminder_types() -> dict[str, ReminderType]:
    """汇总宿主与当前已加载插件登记的提醒类型。"""
    from meridian.plugins.loader import get_loaded_plugins

    registered = {item.id: item for item in _BUILTIN_TYPES}
    for loaded in get_loaded_plugins().plugins.values():
        for item in loaded.context.reminder_types:
            if item.id in registered:
                raise ValueError(f"重复登记提醒类型 {item.id}")
            registered[item.id] = item
    return registered


def registered_reminder_providers() -> dict[str, ReminderProvider]:
    """汇总宿主与当前已加载插件登记的提醒提供商。"""
    from meridian.plugins.loader import get_loaded_plugins

    registered = {item.id: item for item in _BUILTIN_PROVIDERS}
    for loaded in get_loaded_plugins().plugins.values():
        for item in loaded.context.reminder_providers:
            if item.id in registered:
                raise ValueError(f"重复登记提醒提供商 {item.id}")
            registered[item.id] = item
    return registered
