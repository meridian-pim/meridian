"""从结构化字段构造 / 补丁 iCalendar，不重建未知属性。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.alarms import AlarmSpec, apply_alarms, apply_reminder
from meridian.formats.ical.parse import parse
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp, escape_text, split_csv
from meridian.formats.ical.timemodel import TimeType

PRODID = "-//Meridian//REST//EN"
_TEXT_PROPS = frozenset({"SUMMARY", "DESCRIPTION", "LOCATION", "COMMENT"})
# 与 domain.tags.schemas.extract_hashtags / normalize_tag_name 保持一致（ADR 0003）。
# formats 不能 import domain.tags：其 __init__ 会牵出 ResourceService 环。
_TRAILING_TAG = re.compile(r"\s+#([^\s#]+)$")
_ONLY_TAG = re.compile(r"^#([^\s#]+)$")


class UnsetType:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = UnsetType()


def is_unset(value: object) -> bool:
    return isinstance(value, UnsetType)


@dataclass(frozen=True, slots=True, kw_only=True)
class EventFields:
    summary: str
    dtstart: date | datetime
    time_type: str
    dtend: date | datetime | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = field(default_factory=list)
    reminder_minutes: int | None = None
    alarms: list[AlarmSpec] | None = None
    priority: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskFields:
    summary: str
    time_type: str | None = None
    dtstart: date | datetime | None = None
    due: date | datetime | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = field(default_factory=list)
    percent_complete: int | None = None
    completed: datetime | None = None
    priority: int | None = None
    reminder_minutes: int | None = None
    alarms: list[AlarmSpec] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PartialFields:
    summary: str | UnsetType | None = UNSET
    description: str | UnsetType | None = UNSET
    location: str | UnsetType | None = UNSET
    status: str | UnsetType | None = UNSET
    classification: str | UnsetType | None = UNSET
    time_type: str | UnsetType = UNSET
    dtstart: date | datetime | UnsetType | None = UNSET
    dtend: date | datetime | UnsetType | None = UNSET
    due: date | datetime | UnsetType | None = UNSET
    tzid: str | UnsetType | None = UNSET
    rrule: str | UnsetType | None = UNSET
    categories: list[str] | UnsetType | None = UNSET
    percent_complete: int | UnsetType | None = UNSET
    completed: datetime | UnsetType | None = UNSET
    priority: int | UnsetType | None = UNSET
    reminder_minutes: int | UnsetType | None = UNSET
    alarms: list[AlarmSpec] | UnsetType | None = UNSET


def from_event_fields(fields: EventFields, *, uid: str, dtstamp: datetime) -> bytes:
    """用结构化字段构造新的 VEVENT 日历。"""
    event = _component_from_create(
        name="VEVENT",
        summary=fields.summary,
        time_type=fields.time_type,
        dtstart=fields.dtstart,
        dtend=fields.dtend,
        due=None,
        tzid=fields.tzid,
        description=fields.description,
        location=fields.location,
        status=fields.status,
        classification=fields.classification,
        rrule=fields.rrule,
        categories=fields.categories,
        percent_complete=None,
        completed=None,
        priority=fields.priority,
        reminder_minutes=fields.reminder_minutes,
        alarms=fields.alarms,
        uid=uid,
        dtstamp=dtstamp,
    )
    return _wrap_calendar(event)


def from_task_fields(fields: TaskFields, *, uid: str, dtstamp: datetime) -> bytes:
    """用结构化字段构造新的 VTODO 日历。允许省略 DTSTART（无日期）。"""
    event = _component_from_create(
        name="VTODO",
        summary=fields.summary,
        time_type=fields.time_type,
        dtstart=fields.dtstart,
        dtend=None,
        due=fields.due,
        tzid=fields.tzid,
        description=fields.description,
        location=fields.location,
        status=fields.status,
        classification=fields.classification,
        rrule=fields.rrule,
        categories=fields.categories,
        percent_complete=fields.percent_complete,
        completed=fields.completed,
        priority=fields.priority,
        reminder_minutes=fields.reminder_minutes,
        alarms=fields.alarms,
        uid=uid,
        dtstamp=dtstamp,
    )
    return _wrap_calendar(event)


def patch_master(raw: str | bytes, fields: object) -> bytes:
    """只改传入字段；保留属性顺序、X-* 与 VALARM。"""
    parsed = parse(raw)
    apply_partial(parsed.master, fields)
    return serialize(parsed.tree)


def apply_partial(component: CalComponent, fields: object) -> None:
    """把 PartialFields 写进已有组件，未提供的属性不动。"""
    extra_tags = _apply_summary(component, _attr(fields, "summary"))
    _apply_categories(component, _attr(fields, "categories"), extra_tags)
    _apply_optional_text(component, "DESCRIPTION", _attr(fields, "description"))
    _apply_optional_text(component, "LOCATION", _attr(fields, "location"))
    _apply_optional_token(component, "STATUS", _attr(fields, "status"))
    _apply_optional_token(component, "CLASS", _attr(fields, "classification"))
    _apply_optional_token(component, "RRULE", _attr(fields, "rrule"))
    _apply_time_patch(component, fields)
    if component.name == "VTODO":
        _apply_task_patch(component, fields)
    _apply_priority(component, _attr(fields, "priority"))
    alarms = _attr(fields, "alarms")
    if not is_unset(alarms):
        apply_alarms(component, alarms if isinstance(alarms, list) else [])
    else:
        _apply_reminder(component, _attr(fields, "reminder_minutes"))


def format_utc_dtstamp(dtstamp: datetime) -> str:
    if dtstamp.tzinfo is None:
        msg = "dtstamp 必须是 timezone-aware datetime"
        raise ValueError(msg)
    return dtstamp.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")


def merge_categories(base: list[str], extra: list[str]) -> list[str]:
    seen = {normalize_tag_name(item) for item in base}
    out = list(base)
    for item in extra:
        key = normalize_tag_name(item)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _wrap_calendar(main: CalComponent) -> bytes:
    tree = CalComponent(
        name="VCALENDAR",
        props=[
            CalProp("PRODID", (), PRODID),
            CalProp("VERSION", (), "2.0"),
        ],
        components=[main],
    )
    return serialize(tree)


def _component_from_create(
    *,
    name: str,
    summary: str,
    time_type: str | None,
    dtstart: date | datetime | None,
    dtend: date | datetime | None,
    due: date | datetime | None,
    tzid: str | None,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str],
    percent_complete: int | None,
    completed: datetime | None,
    priority: int | None,
    reminder_minutes: int | None,
    alarms: list[AlarmSpec] | None,
    uid: str,
    dtstamp: datetime,
) -> CalComponent:
    clean_summary, extra = extract_hashtags(summary)
    merged = merge_categories(list(categories), extra)
    kind = _resolve_time_type(time_type, dtstart=dtstart, due=due, tzid=tzid)
    props: list[CalProp] = [
        CalProp("UID", (), _ical_token(uid, field="UID")),
        CalProp("DTSTAMP", (), format_utc_dtstamp(dtstamp)),
    ]
    if dtstart is not None:
        if kind is None:
            raise InvalidPayloadError("设置 DTSTART 需要 time_type")
        value, params = format_temporal(dtstart, kind, tzid)
        props.append(CalProp("DTSTART", params, value))
    if name == "VEVENT":
        if kind is None:
            raise InvalidPayloadError("VEVENT 需要 time_type 与 DTSTART")
        if kind is TimeType.DATE or dtend is not None:
            end_value, end_params = _event_dtend(kind, dtstart, dtend, tzid)
            props.append(CalProp("DTEND", end_params, end_value))
    elif due is not None:
        if kind is None:
            raise InvalidPayloadError("设置 DUE 需要 time_type")
        value, params = format_temporal(due, kind, tzid)
        props.append(CalProp("DUE", params, value))
    if clean_summary:
        props.append(CalProp("SUMMARY", (), escape_text(clean_summary)))
    if description:
        props.append(CalProp("DESCRIPTION", (), escape_text(description)))
    if location:
        props.append(CalProp("LOCATION", (), escape_text(location)))
    if classification:
        props.append(CalProp("CLASS", (), _ical_atom(classification, field="CLASS")))
    if status:
        props.append(CalProp("STATUS", (), _ical_atom(status, field="STATUS")))
    if percent_complete is not None:
        props.append(CalProp("PERCENT-COMPLETE", (), str(percent_complete)))
    if completed is not None:
        props.append(CalProp("COMPLETED", (), _format_completed(completed)))
    if priority is not None:
        props.append(CalProp("PRIORITY", (), str(priority)))
    if rrule:
        props.append(CalProp("RRULE", (), _ical_token(rrule, field="RRULE")))
    if merged:
        props.append(CalProp("CATEGORIES", (), ",".join(escape_text(item) for item in merged)))
    created = CalComponent(name=name, props=props)
    if alarms is not None:
        apply_alarms(created, alarms)
    elif reminder_minutes is not None:
        apply_reminder(created, reminder_minutes)
    return created


def _event_dtend(
    kind: TimeType,
    dtstart: date | datetime | None,
    dtend: date | datetime | None,
    tzid: str | None,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    if dtstart is None:
        raise InvalidPayloadError("VEVENT 缺少 DTSTART")
    if kind is TimeType.DATE:
        start_d = _as_date(dtstart)
        end_d = _as_date(dtend) if dtend is not None else None
        exclusive = start_d + timedelta(days=1) if end_d is None or end_d <= start_d else end_d
        return format_temporal(exclusive, kind, tzid)
    if dtend is None:
        return format_temporal(dtstart, kind, tzid)
    return format_temporal(dtend, kind, tzid)


def format_temporal(
    value: date | datetime,
    kind: TimeType,
    tzid: str | None,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    if kind is TimeType.DATE:
        return _as_date(value).strftime("%Y%m%d"), (("VALUE", "DATE"),)
    moment = _as_datetime(value)
    if kind is TimeType.UTC:
        if moment.tzinfo is not None:
            moment = moment.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        return moment.strftime("%Y%m%dT%H%M%SZ"), ()
    if kind is TimeType.ZONED:
        if not tzid:
            raise InvalidPayloadError("zoned time_type 需要 tzid")
        if any(char in tzid for char in '\r\n;:"'):
            raise InvalidPayloadError("非法 tzid", tzid=tzid)
        if moment.tzinfo is not None:
            moment = moment.astimezone(ZoneInfo(tzid)).replace(tzinfo=None)
        return moment.strftime("%Y%m%dT%H%M%S"), (("TZID", tzid),)
    if moment.tzinfo is not None:
        moment = moment.replace(tzinfo=None)
    return moment.strftime("%Y%m%dT%H%M%S"), ()


def _resolve_time_type(
    raw: str | None,
    *,
    dtstart: date | datetime | None,
    due: date | datetime | None,
    tzid: str | None,
) -> TimeType | None:
    if raw is not None:
        try:
            return TimeType(raw)
        except ValueError as exc:
            raise InvalidPayloadError("非法 time_type", time_type=raw) from exc
    sample = dtstart if dtstart is not None else due
    if sample is None:
        return None
    if not isinstance(sample, datetime):
        return TimeType.DATE
    if sample.tzinfo is None:
        return TimeType.ZONED if tzid else TimeType.FLOATING
    if sample.tzinfo.utcoffset(sample) == timedelta(0) and tzid in {None, "UTC"}:
        return TimeType.UTC
    return TimeType.ZONED if tzid else TimeType.UTC


def _apply_summary(component: CalComponent, value: object) -> list[str]:
    if is_unset(value):
        return []
    if value is None:
        component.remove_all("SUMMARY")
        return []
    clean, extra = extract_hashtags(str(value))
    if clean:
        component.replace("SUMMARY", escape_text(clean))
    else:
        component.remove_all("SUMMARY")
    return extra


def _apply_categories(component: CalComponent, value: object, extra: list[str]) -> None:
    if is_unset(value) and not extra:
        return
    if is_unset(value):
        existing = component.get("CATEGORIES")
        base = split_csv(existing.value) if existing is not None else []
    elif value is None:
        base = []
    elif isinstance(value, list):
        base = [str(item) for item in value]
    else:
        raise InvalidPayloadError("categories 必须是列表")
    merged = merge_categories(base, extra)
    if merged:
        component.replace("CATEGORIES", ",".join(escape_text(item) for item in merged))
    else:
        component.remove_all("CATEGORIES")


def _apply_optional_text(component: CalComponent, name: str, value: object) -> None:
    if is_unset(value):
        return
    if value is None or value == "":
        component.remove_all(name)
        return
    stored = escape_text(str(value)) if name.upper() in _TEXT_PROPS else str(value)
    component.replace(name, stored)


def _apply_optional_token(component: CalComponent, name: str, value: object) -> None:
    if is_unset(value):
        return
    if value is None or value == "":
        component.remove_all(name)
        return
    token = str(value)
    checker = _ical_atom if name.upper() in {"STATUS", "CLASS"} else _ical_token
    component.replace(name, checker(token, field=name))


def _ical_token(value: str, *, field: str) -> str:
    if any(char in value for char in "\r\n"):
        raise InvalidPayloadError("非法属性值", property=field)
    return value


def _ical_atom(value: str, *, field: str) -> str:
    if any(char in value for char in "\r\n:;"):
        raise InvalidPayloadError("非法属性值", property=field)
    return value


def _apply_time_patch(component: CalComponent, fields: object) -> None:
    time_type_val = _attr(fields, "time_type")
    tzid_val = _attr(fields, "tzid")
    dtstart_val = _attr(fields, "dtstart")
    dtend_val = _attr(fields, "dtend")
    due_val = _attr(fields, "due")
    if all(is_unset(item) for item in (time_type_val, tzid_val, dtstart_val, dtend_val, due_val)):
        return
    kind = _kind_for_patch(component, time_type_val)
    tzid = None if is_unset(tzid_val) else (str(tzid_val) if tzid_val is not None else None)
    if tzid is None:
        start = component.get("DTSTART") or component.get("DUE")
        tzid = start.param("TZID") if start is not None else None
    if not is_unset(dtstart_val):
        if dtstart_val is None:
            if component.name != "VTODO":
                raise InvalidPayloadError("VEVENT 不能删除 DTSTART")
            component.remove_all("DTSTART")
        else:
            if kind is None:
                raise InvalidPayloadError("设置 DTSTART 需要 time_type")
            if not isinstance(dtstart_val, date):
                raise InvalidPayloadError("dtstart 必须是 date 或 datetime")
            value, params = format_temporal(dtstart_val, kind, tzid)
            component.replace("DTSTART", value, params)
    elif kind is not None and (not is_unset(time_type_val) or not is_unset(tzid_val)):
        existing = component.get("DTSTART")
        if existing is not None:
            rewritten = _reformat_existing(existing, kind, tzid)
            component.replace("DTSTART", rewritten[0], rewritten[1])
    if component.name == "VEVENT" and not is_unset(dtend_val):
        if dtend_val is None:
            component.remove_all("DTEND")
            component.remove_all("DURATION")
        else:
            if kind is None:
                raise InvalidPayloadError("设置 DTEND 需要 time_type")
            if not isinstance(dtend_val, date):
                raise InvalidPayloadError("dtend 必须是 date 或 datetime")
            start_prop = component.get("DTSTART")
            if kind is TimeType.DATE and start_prop is not None:
                start_d = datetime.strptime(start_prop.value[:8], "%Y%m%d").date()  # noqa: DTZ007
                exclusive = _as_date(dtend_val)
                if exclusive <= start_d:
                    exclusive = start_d + timedelta(days=1)
                value, params = format_temporal(exclusive, kind, tzid)
            else:
                value, params = format_temporal(dtend_val, kind, tzid)
            component.replace("DTEND", value, params)
            component.remove_all("DURATION")
    if component.name == "VTODO" and not is_unset(due_val):
        if due_val is None:
            component.remove_all("DUE")
        else:
            if kind is None:
                raise InvalidPayloadError("设置 DUE 需要 time_type")
            if not isinstance(due_val, date):
                raise InvalidPayloadError("due 必须是 date 或 datetime")
            value, params = format_temporal(due_val, kind, tzid)
            component.replace("DUE", value, params)


def _apply_task_patch(component: CalComponent, fields: object) -> None:
    percent = _attr(fields, "percent_complete")
    if not is_unset(percent):
        if percent is None:
            component.remove_all("PERCENT-COMPLETE")
        else:
            component.replace("PERCENT-COMPLETE", str(percent))
    completed = _attr(fields, "completed")
    if not is_unset(completed):
        if completed is None:
            component.remove_all("COMPLETED")
        elif isinstance(completed, datetime):
            component.replace("COMPLETED", _format_completed(completed))


def _apply_priority(component: CalComponent, value: object) -> None:
    if is_unset(value):
        return
    if value is None:
        component.remove_all("PRIORITY")
        return
    component.replace("PRIORITY", str(value))


def _apply_reminder(component: CalComponent, value: object) -> None:
    if is_unset(value):
        return
    if value is None:
        apply_reminder(component, None)
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidPayloadError("reminder_minutes 必须是整数")
    apply_reminder(component, value)


def _kind_for_patch(component: CalComponent, time_type_val: object) -> TimeType | None:
    if not is_unset(time_type_val):
        try:
            return TimeType(str(time_type_val))
        except ValueError as exc:
            raise InvalidPayloadError("非法 time_type", time_type=time_type_val) from exc
    prop = component.get("DTSTART") or component.get("DUE")
    if prop is None:
        return None
    if prop.param("VALUE") == "DATE" or "T" not in prop.value:
        return TimeType.DATE
    if prop.value.endswith("Z"):
        return TimeType.UTC
    if prop.param("TZID"):
        return TimeType.ZONED
    return TimeType.FLOATING


def _reformat_existing(
    prop: CalProp, kind: TimeType, tzid: str | None
) -> tuple[str, tuple[tuple[str, str], ...]]:
    if "T" not in prop.value:
        raw: date | datetime = datetime.strptime(prop.value[:8], "%Y%m%d").date()  # noqa: DTZ007
    else:
        stamp = prop.value.rstrip("Z")
        raw = datetime.strptime(stamp, "%Y%m%dT%H%M%S")  # noqa: DTZ007
        if prop.value.endswith("Z"):
            raw = raw.replace(tzinfo=ZoneInfo("UTC"))
    return format_temporal(raw, kind, tzid)


def _format_completed(value: datetime) -> str:
    if value.tzinfo is None:
        utc = value.replace(tzinfo=ZoneInfo("UTC"))
    else:
        utc = value.astimezone(ZoneInfo("UTC"))
    return utc.strftime("%Y%m%dT%H%M%SZ")


def _as_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value


def _as_datetime(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime(value.year, value.month, value.day)  # noqa: DTZ001


def _attr(fields: object, name: str) -> object:
    return getattr(fields, name, UNSET)


def extract_hashtags(text: str) -> tuple[str, list[str]]:
    """只解析出现在字符串末尾连续段的 #tag，不写入 SUMMARY。"""
    remaining = text.rstrip()
    tags: list[str] = []
    while remaining:
        match = _TRAILING_TAG.search(remaining)
        if match is None:
            only = _ONLY_TAG.fullmatch(remaining)
            if only is not None:
                tags.append(only.group(1))
                remaining = ""
            break
        tags.append(match.group(1))
        remaining = remaining[: match.start()].rstrip()
    tags.reverse()
    return remaining, tags


def normalize_tag_name(raw: str) -> str:
    collapsed = "-".join(raw.strip().split())
    return collapsed.casefold()
