"""结构化联系人字段 → vCard 3.0 树。"""

from __future__ import annotations

import re

from meridian.core.errors import InvalidPayloadError
from meridian.domain.contacts.schemas import (
    ContactAddressFields,
    ContactDateFields,
    ContactFields,
    ContactValue,
)
from meridian.formats.vcard.serialize import serialize
from meridian.formats.vcard.structure import VCard, VCardProp, escape, split_semicolons

_APPLE_OMIT_YEAR = 1604
_SIMPLE_TYPE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
_CUSTOM_SLUG = re.compile(r"[^A-Z0-9-]+")
_RESERVED_X = frozenset({"X-ABLABEL", "X-ABDATE", "X-ABUID"})
_DATE_KINDS = frozenset({"birthday", "anniversary", "custom"})
_DATE_PROP_NAMES = frozenset({"BDAY", "ANNIVERSARY", "X-ANNIVERSARY", "X-ABDATE"})
_PRODID = "-//Meridian//REST//EN"


def from_fields(fields: ContactFields, *, uid: str) -> bytes:
    """从 ContactFields 构造一份新的 vCard 3.0 字节。"""
    if any(char in uid for char in "\r\n:;"):
        raise InvalidPayloadError("非法 UID")
    card = VCard(
        props=[
            VCardProp(None, "VERSION", (), "3.0"),
            VCardProp(None, "PRODID", (), _PRODID),
            VCardProp(None, "UID", (), uid),
        ]
    )
    apply_fields(card, fields, partial=False)
    return serialize(card)


def apply_fields(card: VCard, fields: ContactFields, *, partial: bool) -> None:
    """把字段写进已有 VCard。``partial=True`` 时 None 表示保持原值。"""
    _apply_name(card, fields, partial=partial)
    _apply_fn(card, fields, partial=partial)
    _apply_optional_text(card, "NICKNAME", fields.nickname)
    _apply_optional_text(card, "ORG", fields.organization)
    _apply_optional_text(card, "TITLE", fields.job_title)
    _apply_notes(card, fields)
    if fields.emails is not None or not partial:
        _replace_channels(card, "EMAIL", fields.emails or (), extra_types=("INTERNET",))
    if fields.phones is not None or not partial:
        _replace_channels(card, "TEL", fields.phones or ())
    if fields.addresses is not None or not partial:
        _replace_addresses(card, fields.addresses or ())
    if fields.dates is not None or not partial:
        _replace_dates(card, fields.dates or ())
    _apply_categories(card, fields, partial=partial)
    if fields.custom_fields is not None:
        _apply_custom_fields(card, fields.custom_fields)


def custom_prop_name(key: str) -> str:
    """把 custom_fields 键变成 parse() 能读回的 X-* 属性名。"""
    stripped = key.strip()
    if not stripped:
        raise InvalidPayloadError("自定义字段名不能为空")
    if any(char in stripped for char in "\r\n:;"):
        raise InvalidPayloadError("自定义字段名无效", key=key)
    upper = stripped.upper()
    if upper.startswith("X-"):
        return upper
    slug = _CUSTOM_SLUG.sub("-", upper).strip("-")
    if not slug:
        raise InvalidPayloadError("自定义字段名无效", key=key)
    return f"X-MERIDIAN-CUSTOM-{slug}"


def _apply_fn(card: VCard, fields: ContactFields, *, partial: bool) -> None:
    if not partial:
        card.replace("FN", escape(_compose_fn(fields)))
        return
    if fields.fn is None:
        return
    card.replace("FN", escape(fields.fn))


def _compose_fn(fields: ContactFields) -> str:
    if fields.fn:
        return fields.fn
    parts = [
        fields.prefix or "",
        fields.given_name or "",
        fields.additional or "",
        fields.family_name or "",
        fields.suffix or "",
    ]
    composed = " ".join(part for part in parts if part)
    if composed:
        return composed
    if fields.organization:
        return fields.organization
    if fields.nickname:
        return fields.nickname
    return ""


def _apply_name(card: VCard, fields: ContactFields, *, partial: bool) -> None:
    touched = any(
        value is not None
        for value in (
            fields.family_name,
            fields.given_name,
            fields.additional,
            fields.prefix,
            fields.suffix,
        )
    )
    if partial and not touched:
        return
    parts = _name_parts(card) if partial else ["", "", "", "", ""]
    if fields.family_name is not None:
        parts[0] = fields.family_name
    if fields.given_name is not None:
        parts[1] = fields.given_name
    if fields.additional is not None:
        parts[2] = fields.additional
    if fields.prefix is not None:
        parts[3] = fields.prefix
    if fields.suffix is not None:
        parts[4] = fields.suffix
    card.replace("N", ";".join(escape(part) for part in parts))


def _name_parts(card: VCard) -> list[str]:
    prop = card.get("N")
    parts = split_semicolons(prop.value) if prop is not None else []
    parts += [""] * 5
    return parts[:5]


def _apply_optional_text(card: VCard, name: str, value: str | None) -> None:
    if value is None:
        return
    if value == "":
        card.remove_all(name)
        return
    card.replace(name, escape(value))


def _apply_notes(card: VCard, fields: ContactFields) -> None:
    if fields.notes is None:
        return
    if fields.notes == "":
        card.remove_all("NOTE")
        return
    card.replace("NOTE", escape(fields.notes))


def _apply_categories(card: VCard, fields: ContactFields, *, partial: bool) -> None:
    if fields.categories is None and fields.tags is None:
        if partial:
            return
        names: list[str] = []
    else:
        names = [*(fields.categories or []), *(fields.tags or [])]
    if not names:
        card.remove_all("CATEGORIES")
        return
    card.replace("CATEGORIES", ",".join(escape(item) for item in names))


def _replace_channels(
    card: VCard,
    name: str,
    items: tuple[ContactValue, ...] | list[ContactValue],
    *,
    extra_types: tuple[str, ...] = (),
) -> None:
    _remove_named_with_labels(card, frozenset({name}))
    for item in items:
        value = item.value.strip()
        if not value:
            raise InvalidPayloadError(f"{name} 值不能为空")
        _append_channel(card, name, value, item.label, item.preferred, extra_types)


def _append_channel(
    card: VCard,
    name: str,
    value: str,
    label: str | None,
    preferred: bool,
    extra_types: tuple[str, ...],
) -> None:
    params = _type_params(None, preferred, extra_types=extra_types)
    if label and _SIMPLE_TYPE.fullmatch(label) and label.casefold() not in {"pref", "internet"}:
        # 简单 TYPE 能被 parse() 认成 label；cell/voice 会被 parse 丢掉，改走 X-ABLABEL。
        if label.casefold() in {"cell", "voice"}:
            group = _next_item_group(card)
            card.props.append(VCardProp(group, name, params, escape(value)))
            card.props.append(VCardProp(group, "X-ABLABEL", (), escape(label)))
            return
        params = _type_params(label, preferred, extra_types=extra_types)
        card.props.append(VCardProp(None, name, params, escape(value)))
        return
    if label:
        group = _next_item_group(card)
        card.props.append(VCardProp(group, name, params, escape(value)))
        card.props.append(VCardProp(group, "X-ABLABEL", (), escape(label)))
        return
    card.props.append(VCardProp(None, name, params, escape(value)))


def _type_params(
    label: str | None,
    preferred: bool,
    *,
    extra_types: tuple[str, ...] = (),
) -> tuple[tuple[str, str], ...]:
    params: list[tuple[str, str]] = [("TYPE", item) for item in extra_types]
    if label:
        params.append(("TYPE", label))
    if preferred:
        params.append(("TYPE", "pref"))
    return tuple(params)


def _replace_addresses(
    card: VCard, items: tuple[ContactAddressFields, ...] | list[ContactAddressFields]
) -> None:
    _remove_named_with_labels(card, frozenset({"ADR", "LABEL"}))
    for item in items:
        if _address_empty(item):
            continue
        parts = [
            "",
            "",
            item.street or "",
            item.locality or "",
            item.region or "",
            item.postal_code or "",
            item.country or "",
        ]
        value = ";".join(escape(part) for part in parts)
        if item.label:
            group = _next_item_group(card)
            card.props.append(VCardProp(group, "ADR", (), value))
            card.props.append(VCardProp(group, "X-ABLABEL", (), escape(item.label)))
            if item.formatted:
                card.props.append(VCardProp(group, "LABEL", (), escape(item.formatted)))
        else:
            card.props.append(VCardProp(None, "ADR", (), value))
            if item.formatted:
                card.props.append(VCardProp(None, "LABEL", (), escape(item.formatted)))


def _address_empty(item: ContactAddressFields) -> bool:
    return not any(
        (
            item.label,
            item.street,
            item.locality,
            item.region,
            item.postal_code,
            item.country,
            item.formatted,
        )
    )


def _replace_dates(
    card: VCard, items: tuple[ContactDateFields, ...] | list[ContactDateFields]
) -> None:
    _remove_named_with_labels(card, _DATE_PROP_NAMES)
    for item in items:
        kind = item.kind.strip().casefold()
        if kind not in _DATE_KINDS:
            raise InvalidPayloadError("不支持的日期类型", kind=item.kind)
        if item.month < 1 or item.month > 12 or item.day < 1 or item.day > 31:
            raise InvalidPayloadError("无效日期", month=item.month, day=item.day)
        value, params = _format_date(item.year, item.month, item.day)
        if kind == "birthday":
            card.replace("BDAY", value, params)
        elif kind == "anniversary":
            card.replace("ANNIVERSARY", value, params)
        else:
            group = _next_item_group(card)
            card.props.append(VCardProp(group, "X-ABDATE", params, value))
            if item.label:
                card.props.append(VCardProp(group, "X-ABLABEL", (), escape(item.label)))


def _format_date(year: int | None, month: int, day: int) -> tuple[str, tuple[tuple[str, str], ...]]:
    if year is None:
        return (
            f"{_APPLE_OMIT_YEAR}-{month:02d}-{day:02d}",
            (("X-APPLE-OMIT-YEAR", str(_APPLE_OMIT_YEAR)),),
        )
    return f"{year:04d}-{month:02d}-{day:02d}", ()


def _apply_custom_fields(card: VCard, custom_fields: dict[str, str]) -> None:
    for key, value in custom_fields.items():
        name = custom_prop_name(key)
        if name in _RESERVED_X:
            continue
        if value == "":
            card.remove_all(name)
            continue
        card.replace(name, escape(value))


def _remove_named_with_labels(card: VCard, names: frozenset[str]) -> None:
    groups = {prop.group for prop in card.props if prop.name in names and prop.group}
    card.props = [
        prop
        for prop in card.props
        if prop.name not in names and not (prop.name == "X-ABLABEL" and prop.group in groups)
    ]


def _next_item_group(card: VCard) -> str:
    used = {prop.group for prop in card.props if prop.group}
    index = 1
    while True:
        name = f"item{index}"
        if name not in used:
            return name
        index += 1
