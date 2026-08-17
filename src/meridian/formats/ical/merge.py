"""Compat DAV 字段级合并。纯函数，见 ADR 0003。"""

from __future__ import annotations

from meridian.formats.ical.parse import parse
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent

COMPAT_WRITABLE = {
    "SUMMARY",
    "DESCRIPTION",
    "LOCATION",
    "DTSTART",
    "DTEND",
    "DUE",
    "DURATION",
    "STATUS",
    "PRIORITY",
    "RRULE",
    "CLASS",
    "TRANSP",
}

COMPAT_EXPOSED = COMPAT_WRITABLE | {
    "UID",
    "DTSTAMP",
    "SEQUENCE",
    "CREATED",
    "LAST-MODIFIED",
}


def merge(old_raw: str | bytes, new_raw: str | bytes, profile: str = "legacy") -> bytes:
    del profile  # Profile 只影响投影与容错，不允许改存储语义
    old = parse(old_raw)
    new = parse(new_raw)
    _apply_writable(old.master, new.master)
    _replace_alarms(old.master, new.master)
    _take_if_present(old.master, new.master, "CATEGORIES")
    _take_if_present(old.master, new.master, "RELATED-TO")
    _take_if_present(old.master, new.master, "ATTACH")
    _merge_x_props(old.master, new.master)
    _merge_overrides(old.tree, new.tree)
    return serialize(old.tree)


def compat_project(raw: str | bytes) -> bytes:
    parsed = parse(raw)
    parsed.master.props = [
        prop
        for prop in parsed.master.props
        if prop.name in COMPAT_EXPOSED and not prop.name.startswith("X-")
    ]
    parsed.master.components = [
        child for child in parsed.master.components if child.name == "VALARM"
    ]
    parsed.tree.components = [
        child
        for child in parsed.tree.components
        if child.name == "VTIMEZONE" or child is parsed.master
    ]
    parsed.tree.props = [prop for prop in parsed.tree.props if not prop.name.startswith("X-")]
    return serialize(parsed.tree)


def _apply_writable(old_master: CalComponent, new_master: CalComponent) -> None:
    for name in COMPAT_WRITABLE:
        old_master.remove_all(name)
        old_master.props.extend(new_master.get_all(name))


def _replace_alarms(old_master: CalComponent, new_master: CalComponent) -> None:
    old_master.components = [child for child in old_master.components if child.name != "VALARM"]
    old_master.components.extend(child for child in new_master.components if child.name == "VALARM")


def _take_if_present(old_master: CalComponent, new_master: CalComponent, name: str) -> None:
    if new_master.get(name) is None:
        return
    old_master.remove_all(name)
    old_master.props.extend(new_master.get_all(name))


def _merge_x_props(old_master: CalComponent, new_master: CalComponent) -> None:
    incoming = {prop.name for prop in new_master.props if prop.name.startswith("X-")}
    for name in incoming:
        old_master.remove_all(name)
        old_master.props.extend(new_master.get_all(name))


def _merge_overrides(old_tree: CalComponent, new_tree: CalComponent) -> None:
    new_overrides = [
        child
        for child in new_tree.components
        if child.name in {"VEVENT", "VTODO"} and child.get("RECURRENCE-ID") is not None
    ]
    if not new_overrides:
        return
    old_tree.components = [
        child
        for child in old_tree.components
        if not (child.name in {"VEVENT", "VTODO"} and child.get("RECURRENCE-ID") is not None)
    ]
    old_tree.components.extend(new_overrides)
