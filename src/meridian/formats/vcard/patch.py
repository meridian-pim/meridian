"""在现有 vCard 树上做字段级 PATCH，保留 group 与未知 X-*。"""

from __future__ import annotations

from meridian.domain.contacts.schemas import ContactFields
from meridian.formats.fold import as_bytes
from meridian.formats.vcard.from_fields import apply_fields
from meridian.formats.vcard.serialize import serialize
from meridian.formats.vcard.structure import parse_card


def patch(raw: str | bytes, fields: ContactFields) -> bytes:
    """只改传入字段；其余属性（含未知 X-* 与 group）留在树上。"""
    card = parse_card(as_bytes(raw))
    apply_fields(card, fields, partial=True)
    return serialize(card)
