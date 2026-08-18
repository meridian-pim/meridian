"""版本间结构化字段 diff。纯函数，不碰 session。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.structure import CalComponent
from meridian.formats.vcard.parse import ParsedContact
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.structure import VCard, VCardProp

DiffHunk = dict[str, str | None]

_VCARD_KINDS = frozenset({"vcard", "contact", "contacts"})
_ICAL_KINDS = frozenset(
    {"ical", "event", "events", "task", "tasks", "vevent", "vtodo", "vjournal", "calendar"}
)


def structured_diff(old_raw: str, new_raw: str, component_kind: str) -> list[DiffHunk]:
    """比较两份 raw 的主组件字段，返回 ``[{path, old, new}, ...]``。

    iCalendar：SUMMARY / DESCRIPTION / LOCATION / STATUS / DTSTART / DTEND /
    CATEGORIES / RRULE，以及新增或删除的 X-* 属性名。
    vCard：FN / N / EMAIL / TEL / ORG / NOTE / CATEGORIES，以及 X-* 名增减。
    """
    kind = component_kind.strip().casefold()
    if kind in _VCARD_KINDS:
        return _vcard_diff(parse_vcard(old_raw), parse_vcard(new_raw))
    if kind in _ICAL_KINDS:
        return _ical_diff(parse_ical(old_raw), parse_ical(new_raw))
    raise InvalidPayloadError("不支持的组件类型", component_kind=component_kind)


def _ical_diff(old: ParsedCalendarObject, new: ParsedCalendarObject) -> list[DiffHunk]:
    hunks = _changed_pairs(
        [
            ("SUMMARY", old.summary, new.summary),
            ("DESCRIPTION", old.description, new.description),
            ("LOCATION", old.location, new.location),
            ("STATUS", old.status, new.status),
            ("DTSTART", _cal_prop(old.master, "DTSTART"), _cal_prop(new.master, "DTSTART")),
            ("DTEND", _cal_prop(old.master, "DTEND"), _cal_prop(new.master, "DTEND")),
            ("CATEGORIES", _join(old.categories), _join(new.categories)),
            ("RRULE", old.rrule, new.rrule),
        ]
    )
    hunks.extend(
        _x_name_hunks(
            set(old.x_prop_names),
            set(new.x_prop_names),
            _cal_x_value(old.master),
            _cal_x_value(new.master),
        )
    )
    return hunks


def _vcard_diff(old: ParsedContact, new: ParsedContact) -> list[DiffHunk]:
    hunks = _changed_pairs(
        [
            ("FN", old.fn, new.fn),
            ("N", _vcard_value(old.card.get("N")), _vcard_value(new.card.get("N"))),
            ("EMAIL", _join(f.value for f in old.emails), _join(f.value for f in new.emails)),
            ("TEL", _join(f.value for f in old.phones), _join(f.value for f in new.phones)),
            ("ORG", old.organization, new.organization),
            ("NOTE", old.notes, new.notes),
            ("CATEGORIES", _join(old.categories), _join(new.categories)),
        ]
    )
    hunks.extend(
        _x_name_hunks(
            set(old.x_prop_names),
            set(new.x_prop_names),
            _vcard_x_value(old.card),
            _vcard_x_value(new.card),
        )
    )
    return hunks


def _changed_pairs(pairs: list[tuple[str, str | None, str | None]]) -> list[DiffHunk]:
    return [{"path": path, "old": old, "new": new} for path, old, new in pairs if old != new]


def _x_name_hunks(
    old_names: set[str],
    new_names: set[str],
    old_value: Mapping[str, str | None],
    new_value: Mapping[str, str | None],
) -> list[DiffHunk]:
    hunks: list[DiffHunk] = []
    for name in sorted(new_names - old_names):
        hunks.append({"path": name, "old": None, "new": new_value.get(name)})
    for name in sorted(old_names - new_names):
        hunks.append({"path": name, "old": old_value.get(name), "new": None})
    return hunks


def _join(values: Iterable[str]) -> str | None:
    items = [item for item in values if item]
    if not items:
        return None
    return ",".join(items)


def _cal_prop(master: CalComponent, name: str) -> str | None:
    prop = master.get(name)
    if prop is None:
        return None
    if not prop.params:
        return prop.value
    params = ";".join(f"{key}={value}" for key, value in prop.params)
    return f"{params}:{prop.value}"


def _cal_x_value(master: CalComponent) -> dict[str, str | None]:
    return {prop.name: prop.value for prop in master.props if prop.name.startswith("X-")}


def _vcard_x_value(card: VCard) -> dict[str, str | None]:
    return {prop.name: prop.value for prop in card.props if prop.name.startswith("X-")}


def _vcard_value(prop: VCardProp | None) -> str | None:
    if prop is None:
        return None
    return prop.value
