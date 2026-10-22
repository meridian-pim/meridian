"""逐条识别并更新可编辑的 DISPLAY VALARM，保留所有不支持的闹钟。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.structure import CalComponent, CalProp, escape_text
from meridian.formats.ical.timemodel import parse_duration

type AlarmComplexity = Literal["none", "simple", "complex"]
type AlarmTriggerType = Literal["relative", "absolute"]

COMPLEX_ALARM_MESSAGE = "此提醒由其它客户端设置为复杂闹钟，无法通过简单提醒修改或删除"
_SUPPORTED_PROP_NAMES = frozenset({"ACTION", "TRIGGER", "DESCRIPTION"})


@dataclass(frozen=True, slots=True)
class AlarmSpec:
    """API/UI alarm shape. Relative offsets are signed minutes from START or END."""

    trigger_type: AlarmTriggerType
    offset_minutes: int | None = None
    related: Literal["START", "END"] = "START"
    at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AlarmView:
    complexity: AlarmComplexity
    reminder_minutes: int | None
    alarms: tuple[AlarmSpec, ...] = ()
    unsupported_count: int = 0


def classify_alarms(component: CalComponent) -> AlarmView:
    alarms = [child for child in component.components if child.name == "VALARM"]
    supported = tuple(
        spec for alarm in alarms if (spec := _supported_display_alarm(alarm)) is not None
    )
    if not alarms:
        return AlarmView("none", None)
    # Keep legacy scalar only when the whole alarm set is exactly one legacy-shape alarm.
    first = supported[0] if len(alarms) == len(supported) == 1 else None
    legacy = (
        -first.offset_minutes
        if first
        and first.trigger_type == "relative"
        and first.related == "START"
        and first.offset_minutes is not None
        and first.offset_minutes <= 0
        else None
    )
    return AlarmView(
        "simple" if len(supported) == len(alarms) else "complex",
        legacy,
        supported,
        len(alarms) - len(supported),
    )


def apply_reminder(component: CalComponent, reminder_minutes: int | None) -> None:
    """Legacy scalar write; preserve unsupported alarms and edit supported DISPLAY items."""
    specs = [] if reminder_minutes is None else [AlarmSpec("relative", -reminder_minutes)]
    apply_alarms(component, specs)


def parse_alarm_specs(values: list[dict[str, object]]) -> list[AlarmSpec]:
    specs: list[AlarmSpec] = []
    for value in values:
        kind = value.get("trigger_type")
        related = value.get("related", "START")
        offset = value.get("offset_minutes")
        at_value = value.get("at")
        if kind == "relative" and isinstance(offset, int) and not isinstance(offset, bool):
            if related not in {"START", "END"}:
                raise InvalidPayloadError("relative 提醒 related 必须是 START 或 END")
            specs.append(AlarmSpec("relative", offset, related))
        elif kind == "absolute":
            if related != "START":
                raise InvalidPayloadError("absolute 提醒不得指定 related")
            if isinstance(at_value, str):
                try:
                    at_value = datetime.fromisoformat(at_value.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise InvalidPayloadError("absolute 提醒 at 不是有效 ISO 8601 时间") from exc
            if not isinstance(at_value, datetime) or at_value.tzinfo is None:
                raise InvalidPayloadError("absolute 提醒 at 必须是带时区的 ISO 8601 时间")
            specs.append(AlarmSpec("absolute", at=at_value))
        else:
            raise InvalidPayloadError("提醒必须是 relative 或 absolute DISPLAY 闹钟")
    return specs


def apply_alarms(component: CalComponent, specs: list[AlarmSpec]) -> None:
    supported = [
        child
        for child in component.components
        if child.name == "VALARM" and _supported_display_alarm(child)
    ]
    description = (
        next((alarm.text("DESCRIPTION") for alarm in supported if alarm.text("DESCRIPTION")), None)
        or "Reminder"
    )
    remaining = iter(specs)
    updated: list[CalComponent] = []
    for child in component.components:
        if child.name != "VALARM" or _supported_display_alarm(child) is None:
            updated.append(child)
            continue
        spec = next(remaining, None)
        if spec is not None:
            updated.append(_simple_valarm(spec, description))
    updated.extend(_simple_valarm(spec, description) for spec in remaining)
    component.components = updated


def format_relative_trigger(minutes: int) -> str:
    """Legacy positive minutes-before-start value to an RFC duration."""
    return _format_duration(-minutes)


def _format_duration(offset_minutes: int) -> str:
    seconds = offset_minutes * 60
    if seconds == 0:
        return "PT0S"
    sign = "-" if seconds < 0 else ""
    days, remainder = divmod(abs(seconds), 86400)
    hours, remainder = divmod(remainder, 3600)
    mins, seconds = divmod(remainder, 60)
    parts = [f"{sign}P"]
    if days:
        parts.append(f"{days}D")
    if hours or mins or seconds:
        parts.append("T")
        if hours:
            parts.append(f"{hours}H")
        if mins:
            parts.append(f"{mins}M")
        if seconds:
            parts.append(f"{seconds}S")
    return "".join(parts)


def _supported_display_alarm(alarm: CalComponent) -> AlarmSpec | None:
    if alarm.components or any(prop.name not in _SUPPORTED_PROP_NAMES for prop in alarm.props):
        return None
    names = [prop.name for prop in alarm.props]
    if any(names.count(name) != 1 for name in ("ACTION", "TRIGGER", "DESCRIPTION")):
        return None
    action, trigger, description = (
        alarm.get("ACTION"),
        alarm.get("TRIGGER"),
        alarm.get("DESCRIPTION"),
    )
    if (
        action is None
        or action.params
        or action.value.casefold() != "display"
        or trigger is None
        or description is None
        or description.params
    ):
        return None
    value_type = next((v.upper() for k, v in trigger.params if k.upper() == "VALUE"), "DURATION")
    if len({key.upper() for key, _ in trigger.params}) != len(trigger.params):
        return None
    params = {k.upper(): (v if k.upper() == "TZID" else v.upper()) for k, v in trigger.params}
    if set(params) - {"VALUE", "RELATED", "TZID"}:
        return None
    if value_type == "DATE-TIME":
        try:
            raw = trigger.value
            if "TZID" in params or not raw.endswith("Z"):
                return None
            at = datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            return AlarmSpec("absolute", at=at)
        except (ValueError, KeyError):
            return None
    if value_type != "DURATION":
        return None
    if "TZID" in params:
        return None
    related = params.get("RELATED", "START")
    if related not in {"START", "END"}:
        return None
    try:
        delta = parse_duration(trigger.value)
    except InvalidPayloadError:
        return None
    seconds = int(delta.total_seconds())
    if timedelta(seconds=seconds) != delta or seconds % 60:
        return None
    return AlarmSpec("relative", offset_minutes=seconds // 60, related=related)  # type: ignore[arg-type]


def _simple_valarm(spec: AlarmSpec, description: str) -> CalComponent:
    if spec.trigger_type == "relative":
        if isinstance(spec.offset_minutes, bool) or not isinstance(spec.offset_minutes, int):
            raise InvalidPayloadError("相对提醒 offset_minutes 必须是整数")
        if spec.related not in {"START", "END"}:
            raise InvalidPayloadError("relative 提醒 related 必须是 START 或 END")
        trigger = CalProp(
            "TRIGGER",
            (("RELATED", spec.related),) if spec.related == "END" else (),
            _format_duration(spec.offset_minutes),
        )
    else:
        at = spec.at
        if at is None or at.tzinfo is None or at.utcoffset() is None:
            raise InvalidPayloadError("absolute 提醒 at 必须是带时区的 datetime")
        value = at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        params = (("VALUE", "DATE-TIME"),)
        trigger = CalProp("TRIGGER", params, value)
    return CalComponent(
        name="VALARM",
        props=[
            CalProp("ACTION", (), "DISPLAY"),
            trigger,
            CalProp("DESCRIPTION", (), escape_text(description)),
        ],
    )
