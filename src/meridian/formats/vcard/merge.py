"""Compat CardDAV 字段级合并。"""

from __future__ import annotations

from meridian.formats.vcard.parse import parse
from meridian.formats.vcard.serialize import serialize

COMPAT_WRITABLE = {
    "FN",
    "N",
    "NICKNAME",
    "ORG",
    "TITLE",
    "TEL",
    "EMAIL",
    "ADR",
    "NOTE",
    "BDAY",
    "CATEGORIES",
}


def merge(old_raw: str | bytes, new_raw: str | bytes, profile: str = "legacy") -> bytes:
    del profile
    old = parse(old_raw)
    new = parse(new_raw)
    for name in COMPAT_WRITABLE:
        old.card.props = [prop for prop in old.card.props if prop.name != name]
        old.card.props.extend(new.card.get_all(name))
    incoming_x = {prop.name for prop in new.card.props if prop.name.startswith("X-")}
    for name in incoming_x:
        old.card.props = [prop for prop in old.card.props if prop.name != name]
        old.card.props.extend(new.card.get_all(name))
    return serialize(old.card)


def compat_project(raw: str | bytes) -> bytes:
    parsed = parse(raw)
    keep = COMPAT_WRITABLE | {"UID", "VERSION", "REV", "PRODID"}
    parsed.card.props = [
        prop for prop in parsed.card.props if prop.name in keep and not prop.name.startswith("X-")
    ]
    return serialize(parsed.card)
