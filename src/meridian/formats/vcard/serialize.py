"""vCard 写回。"""

from __future__ import annotations

from meridian.formats.fold import canonical_bytes
from meridian.formats.vcard.structure import VCard, serialize_card


def serialize(card: VCard) -> bytes:
    return canonical_bytes(serialize_card(card))
