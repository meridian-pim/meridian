"""VALARM 简单提醒识别与写入。

Web UI 只表达「开始前 N 分钟的一条 DISPLAY 提醒」。其它客户端写入的闹钟
可能远更丰富；一旦无法无损映射，必须标为 ``complex``，禁止用简单字段覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.structure import CalComponent, CalProp, escape_text
from meridian.formats.ical.timemodel import parse_duration

type AlarmComplexity = Literal["none", "simple", "complex"]

COMPLEX_ALARM_MESSAGE = "此提醒由其它客户端设置为复杂闹钟，无法通过简单提醒修改或删除"

_SIMPLE_PROP_NAMES = frozenset({"ACTION", "TRIGGER", "DESCRIPTION"})
_ALLOWED_TRIGGER_PARAMS = frozenset({"VALUE", "RELATED"})


@dataclass(frozen=True, slots=True)
class AlarmView:
    complexity: AlarmComplexity
    reminder_minutes: int | None


def classify_alarms(component: CalComponent) -> AlarmView:
    """根据主/覆盖组件上的 VALARM 判定 none / simple / complex。"""
    alarms = [child for child in component.components if child.name == "VALARM"]
    if not alarms:
        return AlarmView("none", None)
    if len(alarms) != 1:
        return AlarmView("complex", None)
    minutes = _simple_display_minutes(alarms[0])
    if minutes is None:
        return AlarmView("complex", None)
    return AlarmView("simple", minutes)


def apply_reminder(component: CalComponent, reminder_minutes: int | None) -> None:
    """写入或删除简单 DISPLAY 提醒。现有闹钟为 complex 时拒绝，不静默覆盖。"""
    view = classify_alarms(component)
    if view.complexity == "complex":
        raise InvalidPayloadError(COMPLEX_ALARM_MESSAGE)
    if reminder_minutes is None:
        _remove_alarms(component)
        return
    minutes = _require_minutes(reminder_minutes)
    description = _existing_description(component)
    _remove_alarms(component)
    component.components.append(_simple_valarm(minutes, description))


def format_relative_trigger(minutes: int) -> str:
    """把「开始前 N 分钟」写成相对 TRIGGER（0 为开始时）。"""
    _require_minutes(minutes)
    if minutes == 0:
        return "PT0S"
    days, remainder = divmod(minutes, 1440)
    hours, mins = divmod(remainder, 60)
    parts = ["-P"]
    if days:
        parts.append(f"{days}D")
    if hours or mins:
        parts.append("T")
        if hours:
            parts.append(f"{hours}H")
        if mins:
            parts.append(f"{mins}M")
    return "".join(parts)


def _simple_display_minutes(alarm: CalComponent) -> int | None:
    if alarm.components:
        return None
    names = [prop.name for prop in alarm.props]
    if any(name not in _SIMPLE_PROP_NAMES for name in names):
        return None
    if names.count("ACTION") != 1 or names.count("TRIGGER") != 1:
        return None
    action = alarm.get("ACTION")
    trigger = alarm.get("TRIGGER")
    if action is None or trigger is None:
        return None
    if action.params or action.value.casefold() != "display":
        return None
    return _relative_before_start_minutes(trigger)


def _relative_before_start_minutes(trigger: CalProp) -> int | None:
    for key, value in trigger.params:
        name = key.upper()
        if name not in _ALLOWED_TRIGGER_PARAMS:
            return None
        if name == "VALUE" and value.upper() != "DURATION":
            return None
        if name == "RELATED" and value.upper() != "START":
            return None
    try:
        delta = parse_duration(trigger.value)
    except InvalidPayloadError:
        return None
    seconds = int(delta.total_seconds())
    if seconds > 0:
        return None
    if timedelta(seconds=seconds) != delta:
        return None
    if seconds % 60 != 0:
        return None
    return -seconds // 60


def _require_minutes(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidPayloadError("reminder_minutes 必须是整数")
    if value < 0:
        raise InvalidPayloadError("reminder_minutes 不能为负数")
    return value


def _remove_alarms(component: CalComponent) -> None:
    component.components = [child for child in component.components if child.name != "VALARM"]


def _existing_description(component: CalComponent) -> str:
    for child in component.components:
        if child.name != "VALARM":
            continue
        text = child.text("DESCRIPTION")
        if text:
            return text
    return "Reminder"


def _simple_valarm(minutes: int, description: str) -> CalComponent:
    return CalComponent(
        name="VALARM",
        props=[
            CalProp("ACTION", (), "DISPLAY"),
            CalProp("TRIGGER", (), format_relative_trigger(minutes)),
            CalProp("DESCRIPTION", (), escape_text(description)),
        ],
    )
