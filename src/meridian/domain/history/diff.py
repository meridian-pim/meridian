"""版本间结构化字段 diff。纯函数，不碰 session。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.structure import CalComponent, CalProp
from meridian.formats.vcard.parse import ParsedContact
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.structure import VCardProp

DiffHunk = dict[str, str | None]

_VCARD_KINDS = frozenset({"vcard", "contact", "contacts"})
_ICAL_KINDS = frozenset(
    {"ical", "event", "events", "task", "tasks", "vevent", "vtodo", "vjournal", "calendar"}
)
# 每次保存都会刷新，对比时忽略，否则几乎每版都像「有改动」。
_ICAL_SKIP = frozenset({"DTSTAMP", "LAST-MODIFIED", "PRODID", "CALSCALE", "VERSION", "SEQUENCE"})
_VCARD_SKIP = frozenset({"VERSION", "REV", "PRODID", "PHOTO"})


def structured_diff(old_raw: str, new_raw: str, component_kind: str) -> list[DiffHunk]:
    """比较两份 raw 的主组件字段，返回 ``[{path, old, new}, ...]``。

    比较主组件上除时间戳类噪声外的全部属性（含 X-* 取值变化），
    以及 VALARM 子组件；vCard 的 PHOTO 只比有无 / 内容哈希。
    """
    kind = component_kind.strip().casefold()
    if kind in _VCARD_KINDS:
        return _vcard_diff(parse_vcard(old_raw), parse_vcard(new_raw))
    if kind in _ICAL_KINDS:
        return _ical_diff(parse_ical(old_raw), parse_ical(new_raw))
    raise InvalidPayloadError("不支持的组件类型", component_kind=component_kind)


def _ical_diff(old: ParsedCalendarObject, new: ParsedCalendarObject) -> list[DiffHunk]:
    hunks = _prop_hunks(old.master.props, new.master.props, _ICAL_SKIP)
    old_alarm = _alarm_blob(old.master)
    new_alarm = _alarm_blob(new.master)
    if old_alarm != new_alarm:
        hunks.append({"path": "VALARM", "old": old_alarm, "new": new_alarm})
    return hunks


def _vcard_diff(old: ParsedContact, new: ParsedContact) -> list[DiffHunk]:
    hunks = _prop_hunks(old.card.props, new.card.props, _VCARD_SKIP)
    old_photo = old.photo_hash if old.has_photo else None
    new_photo = new.photo_hash if new.has_photo else None
    if old_photo != new_photo:
        hunks.append({"path": "PHOTO", "old": old_photo, "new": new_photo})
    return hunks


def _prop_hunks(
    old_props: Iterable[CalProp | VCardProp],
    new_props: Iterable[CalProp | VCardProp],
    skip: frozenset[str],
) -> list[DiffHunk]:
    old_map = _grouped_values(old_props, skip)
    new_map = _grouped_values(new_props, skip)
    return [
        {"path": name, "old": old_map.get(name), "new": new_map.get(name)}
        for name in sorted(set(old_map) | set(new_map))
        if old_map.get(name) != new_map.get(name)
    ]


def _grouped_values(props: Iterable[CalProp | VCardProp], skip: frozenset[str]) -> dict[str, str]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for prop in props:
        if prop.name in skip:
            continue
        grouped[prop.name].append(_fingerprint(prop))
    return {name: "\n".join(values) for name, values in grouped.items()}


def _fingerprint(prop: CalProp | VCardProp) -> str:
    if not prop.params:
        return prop.value
    params = ";".join(f"{key}={value}" for key, value in prop.params)
    return f"{params}:{prop.value}"


def _alarm_blob(master: CalComponent) -> str | None:
    lines: list[str] = []
    for component in master.components:
        if component.name != "VALARM":
            continue
        for prop in component.props:
            if prop.name in _ICAL_SKIP:
                continue
            lines.append(f"{prop.name}:{_fingerprint(prop)}")
    if not lines:
        return None
    return "\n".join(lines)
