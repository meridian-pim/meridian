"""PartialFields / EventFields / TaskFields ↔ 覆盖层 JSON。"""

from __future__ import annotations

from datetime import UTC, date, datetime

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.alarms import AlarmSpec, parse_alarm_specs
from meridian.formats.ical.from_fields import (
    UNSET,
    EventFields,
    PartialFields,
    TaskFields,
    is_unset,
)

OVERLAY_PATCH_FIELDS = (
    "summary",
    "description",
    "location",
    "status",
    "dtstart",
    "dtend",
    "due",
    "percent_complete",
    "priority",
    "tzid",
    "time_type",
    "rrule",
    "categories",
    "completed",
    "classification",
    "alarms",
)


def json_overlay_value(value: object) -> object:
    """datetime/date 写成 isoformat；naive datetime 视为 UTC。"""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC).isoformat()
    if isinstance(value, list) and all(isinstance(item, AlarmSpec) for item in value):
        return [
            {
                "trigger_type": item.trigger_type,
                "offset_minutes": item.offset_minutes,
                "related": item.related,
                "at": item.at.isoformat() if item.at is not None else None,
            }
            for item in value
        ]
    return value


def partial_to_overlay_patch(fields: PartialFields) -> dict[str, object]:
    patch: dict[str, object] = {}
    for name in OVERLAY_PATCH_FIELDS:
        value = getattr(fields, name, UNSET)
        if is_unset(value):
            continue
        patch[name] = json_overlay_value(value)
    if not patch:
        raise InvalidPayloadError("覆盖层补丁不能为空")
    return patch


def event_fields_to_overlay_patch(fields: EventFields) -> dict[str, object]:
    patch: dict[str, object] = {
        "summary": fields.summary,
        "dtstart": json_overlay_value(fields.dtstart),
        "time_type": fields.time_type,
        "component_type": "VEVENT",
    }
    _put_optional(
        patch,
        dtend=fields.dtend,
        tzid=fields.tzid,
        description=fields.description,
        location=fields.location,
        status=fields.status,
        classification=fields.classification,
        rrule=fields.rrule,
        categories=fields.categories,
        priority=fields.priority,
        alarms=fields.alarms,
    )
    return patch


def task_fields_to_overlay_patch(fields: TaskFields) -> dict[str, object]:
    if fields.dtstart is None:
        raise InvalidPayloadError("覆盖层新增需要 dtstart")
    patch: dict[str, object] = {
        "summary": fields.summary,
        "dtstart": json_overlay_value(fields.dtstart),
        "component_type": "VTODO",
    }
    if fields.time_type is not None:
        patch["time_type"] = fields.time_type
    _put_optional(
        patch,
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
        alarms=fields.alarms,
    )
    return patch


def event_fields_from_patch(patch: dict[str, object]) -> EventFields:
    dtstart = _as_temporal(patch.get("dtstart"))
    if dtstart is None:
        raise InvalidPayloadError("覆盖层新增需要 dtstart")
    time_type = patch.get("time_type")
    if not isinstance(time_type, str) or not time_type:
        time_type = _guess_time_type(dtstart)
    summary = patch.get("summary")
    return EventFields(
        summary=summary if isinstance(summary, str) and summary else "(无标题)",
        dtstart=dtstart,
        time_type=time_type,
        dtend=_as_temporal(patch.get("dtend")),
        tzid=_as_str(patch.get("tzid")),
        description=_as_str(patch.get("description")),
        location=_as_str(patch.get("location")),
        status=_as_str(patch.get("status")),
        classification=_as_str(patch.get("classification")),
        rrule=_as_str(patch.get("rrule")),
        categories=_as_str_list(patch.get("categories")),
        priority=_as_int(patch.get("priority")),
        alarms=_parse_alarms(patch.get("alarms")),
    )


def task_fields_from_patch(patch: dict[str, object]) -> TaskFields:
    dtstart = _as_temporal(patch.get("dtstart"))
    time_type = patch.get("time_type")
    if not isinstance(time_type, str):
        time_type = _guess_time_type(dtstart) if dtstart is not None else None
    summary = patch.get("summary")
    completed = _as_temporal(patch.get("completed"))
    if completed is not None and not isinstance(completed, datetime):
        completed = datetime(completed.year, completed.month, completed.day, tzinfo=UTC)
    return TaskFields(
        summary=summary if isinstance(summary, str) and summary else "(无标题)",
        time_type=time_type,
        dtstart=dtstart,
        due=_as_temporal(patch.get("due")),
        tzid=_as_str(patch.get("tzid")),
        description=_as_str(patch.get("description")),
        location=_as_str(patch.get("location")),
        status=_as_str(patch.get("status")),
        classification=_as_str(patch.get("classification")),
        rrule=_as_str(patch.get("rrule")),
        categories=_as_str_list(patch.get("categories")),
        percent_complete=_as_int(patch.get("percent_complete")),
        completed=completed,
        priority=_as_int(patch.get("priority")),
        alarms=_parse_alarms(patch.get("alarms")),
    )


def _put_optional(patch: dict[str, object], **values: object) -> None:
    for name, value in values.items():
        if value is None:
            continue
        if name == "categories" and value == []:
            continue
        patch[name] = json_overlay_value(value)


def _as_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _parse_alarms(value: object) -> list[AlarmSpec] | None:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        return None
    return parse_alarm_specs(value)


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    return None


def _as_temporal(value: object) -> date | datetime | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _guess_time_type(value: date | datetime) -> str:
    if not isinstance(value, datetime):
        return "date"
    if value.tzinfo is None:
        return "floating"
    return "zoned"
