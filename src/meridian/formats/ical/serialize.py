"""写回时保持属性顺序稳定。"""

from __future__ import annotations

from meridian.formats.fold import canonical_bytes
from meridian.formats.ical.parse import parse
from meridian.formats.ical.structure import CalComponent, escape_text, serialize_tree

_TEXT_PROPS = {"SUMMARY", "DESCRIPTION", "LOCATION", "COMMENT"}


def serialize(tree: CalComponent) -> bytes:
    return canonical_bytes(serialize_tree(tree))


def set_master_text(raw: str | bytes, name: str, value: str | None) -> bytes:
    parsed = parse(raw)
    if value is None:
        parsed.master.remove_all(name)
    else:
        stored = escape_text(value) if name.upper() in _TEXT_PROPS else value
        parsed.master.replace(name.upper(), stored)
    return serialize(parsed.tree)


def replace_categories(raw: str | bytes, categories: list[str]) -> bytes:
    parsed = parse(raw)
    if categories:
        joined = ",".join(escape_text(item) for item in categories)
        parsed.master.replace("CATEGORIES", joined)
    else:
        parsed.master.remove_all("CATEGORIES")
    return serialize(parsed.tree)
