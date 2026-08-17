"""vCard 3.0 ⇄ 4.0 关键差异。"""

from __future__ import annotations

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import canonical_bytes
from meridian.formats.vcard.parse import parse_partial_date
from meridian.formats.vcard.structure import VCard, VCardProp, parse_card, serialize_card


def to_version(raw: str | bytes, version: str) -> bytes:
    if version not in {"3.0", "4.0"}:
        raise InvalidPayloadError(f"不支持的 vCard 版本: {version}")
    card = parse_card(raw)
    current = card.text("VERSION") or "3.0"
    if current == version:
        return canonical_bytes(serialize_card(card))

    card.replace("VERSION", version)

    bday = card.get("BDAY")
    if bday is not None:
        year, month, day = parse_partial_date(bday.value)
        bday.value = _format_bday(year, month, day, version)

    if version == "4.0":
        _promote_anniversary(card)
        if card.get("KIND") is None:
            card.props.append(VCardProp(None, "KIND", (), "individual"))
    else:
        _demote_anniversary(card)
        card.remove_all("KIND")

    return canonical_bytes(serialize_card(card))


def _format_bday(year: int | None, month: int, day: int, version: str) -> str:
    if year is None:
        return f"--{month:02d}{day:02d}" if version == "4.0" else f"--{month:02d}-{day:02d}"
    if version == "4.0":
        return f"{year:04d}{month:02d}{day:02d}"
    return f"{year:04d}-{month:02d}-{day:02d}"


def _promote_anniversary(card: VCard) -> None:
    if card.get("ANNIVERSARY") is None:
        x_anniversary = card.get("X-ANNIVERSARY")
        source = x_anniversary or next(
            (prop for prop in card.get_all("X-ABDATE") if prop.group), None
        )
        if source is not None:
            year, month, day = parse_partial_date(source.value)
            card.props.append(
                VCardProp(None, "ANNIVERSARY", (), _format_bday(year, month, day, "4.0"))
            )
    card.remove_all("X-ANNIVERSARY")


def _demote_anniversary(card: VCard) -> None:
    anniversary = card.get("ANNIVERSARY")
    if anniversary is None:
        return
    year, month, day = parse_partial_date(anniversary.value)
    formatted = _format_bday(year, month, day, "3.0")
    if card.get("X-ANNIVERSARY") is None:
        card.props.append(VCardProp(None, "X-ANNIVERSARY", (), formatted))
    if any(prop.name == "X-ABDATE" for prop in card.props):
        card.remove_all("ANNIVERSARY")
        return
    card.remove_all("ANNIVERSARY")
    card.props.append(VCardProp("item1", "X-ABDATE", (("VALUE", "DATE"),), formatted))
    card.props.append(VCardProp("item1", "X-ABLABEL", (), "_$!<Anniversary>!$_"))
