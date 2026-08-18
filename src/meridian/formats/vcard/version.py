"""vCard 3.0 ⇄ 4.0 关键差异。"""

from __future__ import annotations

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import canonical_bytes
from meridian.formats.vcard.parse import parse_contact_date
from meridian.formats.vcard.structure import VCard, VCardProp, parse_card, serialize_card

_OMIT = "X-APPLE-OMIT-YEAR"
_APPLE_OMIT_YEAR = 1604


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
        _rewrite_date_prop(bday, version)

    if version == "4.0":
        _promote_anniversary(card)
        if card.get("KIND") is None:
            card.props.append(VCardProp(None, "KIND", (), "individual"))
    else:
        _demote_anniversary(card)
        card.remove_all("KIND")

    anniversary = card.get("ANNIVERSARY")
    if anniversary is not None:
        _rewrite_date_prop(anniversary, version)
    x_anniversary = card.get("X-ANNIVERSARY")
    if x_anniversary is not None:
        _rewrite_yearless_date_prop(x_anniversary, version)
    for prop in card.get_all("X-ABDATE"):
        try:
            _rewrite_yearless_date_prop(prop, version)
        except InvalidPayloadError:
            continue

    return canonical_bytes(serialize_card(card))


def _without_omit(
    params: tuple[tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    return tuple((key, value) for key, value in params if key.upper() != _OMIT)


def _with_omit(
    params: tuple[tuple[str, str], ...], year: int = _APPLE_OMIT_YEAR
) -> tuple[tuple[str, str], ...]:
    return (*_without_omit(params), (_OMIT, str(year)))


def _format_bday(year: int | None, month: int, day: int, version: str) -> str:
    if year is None:
        if version == "4.0":
            return f"--{month:02d}{day:02d}"
        return f"{_APPLE_OMIT_YEAR}-{month:02d}-{day:02d}"
    if version == "4.0":
        return f"{year:04d}{month:02d}{day:02d}"
    return f"{year:04d}-{month:02d}-{day:02d}"


def _set_date_value(prop: VCardProp, year: int | None, month: int, day: int, version: str) -> None:
    """按目标版本写入日期值；无年份时同步 X-APPLE-OMIT-YEAR。"""
    prop.value = _format_bday(year, month, day, version)
    if year is None:
        if version == "4.0":
            prop.params = _without_omit(prop.params)
        else:
            prop.params = _with_omit(prop.params)


def _rewrite_date_prop(prop: VCardProp, version: str) -> None:
    year, month, day = parse_contact_date(prop)
    _set_date_value(prop, year, month, day, version)


def _rewrite_yearless_date_prop(prop: VCardProp, version: str) -> None:
    year, month, day = parse_contact_date(prop)
    if year is not None:
        return
    _set_date_value(prop, year, month, day, version)


def _promote_anniversary(card: VCard) -> None:
    if card.get("ANNIVERSARY") is None:
        x_anniversary = card.get("X-ANNIVERSARY")
        source = x_anniversary or next(
            (prop for prop in card.get_all("X-ABDATE") if prop.group), None
        )
        if source is not None:
            year, month, day = parse_contact_date(source)
            card.props.append(
                VCardProp(None, "ANNIVERSARY", (), _format_bday(year, month, day, "4.0"))
            )
    card.remove_all("X-ANNIVERSARY")


def _demote_anniversary(card: VCard) -> None:
    anniversary = card.get("ANNIVERSARY")
    if anniversary is None:
        return
    year, month, day = parse_contact_date(anniversary)
    formatted = _format_bday(year, month, day, "3.0")
    omit_params = _with_omit(()) if year is None else ()
    if card.get("X-ANNIVERSARY") is None:
        card.props.append(VCardProp(None, "X-ANNIVERSARY", omit_params, formatted))
    if any(prop.name == "X-ABDATE" for prop in card.props):
        card.remove_all("ANNIVERSARY")
        return
    card.remove_all("ANNIVERSARY")
    ab_params: tuple[tuple[str, str], ...] = (("VALUE", "DATE"),)
    if year is None:
        ab_params = _with_omit(ab_params)
    card.props.append(VCardProp("item1", "X-ABDATE", ab_params, formatted))
    card.props.append(VCardProp("item1", "X-ABLABEL", (), "_$!<Anniversary>!$_"))
