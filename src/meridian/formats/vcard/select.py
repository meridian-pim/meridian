"""address-data 属性子集。"""

from __future__ import annotations

from meridian.formats.vcard.serialize import serialize
from meridian.formats.vcard.structure import parse_card
from meridian.formats.vcard.version import to_version


def select_props(
    raw: str | bytes, names: frozenset[str] | None, *, version: str | None = None
) -> bytes:
    payload: str | bytes = to_version(raw, version) if version in {"3.0", "4.0"} else raw
    card = parse_card(payload)
    if names is None:
        return serialize(card)

    want = {name.upper() for name in names} | {"VERSION"}
    label_groups = {prop.group for prop in card.props if prop.group and prop.name in want}
    card.props = [
        prop
        for prop in card.props
        if prop.name in want
        or (prop.name == "X-ABLABEL" and prop.group is not None and prop.group in label_groups)
    ]
    return serialize(card)
