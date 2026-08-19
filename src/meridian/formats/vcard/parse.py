"""raw_vcard → ParsedContact。"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import as_bytes
from meridian.formats.vcard.structure import (
    VCard,
    VCardProp,
    parse_card,
    split_semicolons,
    unescape,
)

_DATE_RE = re.compile(r"^(?:(\d{4})-?)?(\d{2})-?(\d{2})$|^--(\d{2})-?(\d{2})$")


@dataclass
class ContactField:
    value: str
    label: str | None
    preferred: bool
    position: int
    group: str | None = None


@dataclass
class ContactAddress:
    label: str | None
    street: str | None
    locality: str | None
    region: str | None
    postal_code: str | None
    country: str | None
    formatted: str | None
    position: int
    group: str | None = None


@dataclass
class ContactDate:
    kind: str
    label: str | None
    year: int | None
    month: int
    day: int
    position: int
    group: str | None = None


@dataclass
class ParsedContact:
    card: VCard
    uid: str
    version: str
    fn: str | None
    family_name: str | None
    given_name: str | None
    additional_name: str | None
    name_prefix: str | None
    name_suffix: str | None
    nickname: str | None
    organization: str | None
    job_title: str | None
    notes: str | None
    emails: list[ContactField]
    phones: list[ContactField]
    addresses: list[ContactAddress]
    dates: list[ContactDate]
    categories: list[str]
    has_photo: bool
    photo_hash: str | None
    custom_fields: dict[str, str] = field(default_factory=dict)
    x_prop_names: tuple[str, ...] = ()


# 已映射到联系人结构化字段的属性，不进「其它信息」。
# ``X-MERIDIAN-CUSTOM-*`` 走 custom_fields，也不列入。
_STRUCTURED_PROP_NAMES = frozenset(
    {
        "VERSION",
        "UID",
        "FN",
        "N",
        "NICKNAME",
        "ORG",
        "TITLE",
        "NOTE",
        "EMAIL",
        "TEL",
        "ADR",
        "BDAY",
        "ANNIVERSARY",
        "PHOTO",
        "CATEGORIES",
        "PRODID",
        "REV",
        "X-ANNIVERSARY",
        "X-ABDATE",
        "X-ABUID",
    }
)
_CUSTOM_PROP_PREFIX = "X-MERIDIAN-CUSTOM-"


@dataclass(frozen=True, slots=True)
class UnstructuredProperty:
    name: str
    value: str
    params: dict[str, str]
    group: str | None = None


def unstructured_properties(parsed: ParsedContact) -> list[UnstructuredProperty]:
    """未进入结构化字段的 vCard 属性（含 Apple ``X-ABLABEL``、未知 ``X-*``）。

    前端没有 vCard 解析器，按 ``name: value`` 渲染即可。``name`` 在有 group
    时带 ``item1.X-ABLABEL`` 前缀，与客户端原文一致。
    """
    items: list[UnstructuredProperty] = []
    for prop in parsed.card.props:
        if prop.name in _STRUCTURED_PROP_NAMES:
            continue
        if prop.name.startswith(_CUSTOM_PROP_PREFIX):
            continue
        params: dict[str, str] = {}
        for key, value in prop.params:
            params[key] = value
        label = f"{prop.group}.{prop.name}" if prop.group else prop.name
        items.append(
            UnstructuredProperty(
                name=label,
                value=unescape(prop.value),
                params=params,
                group=prop.group,
            )
        )
    return items


def parse(raw: str | bytes) -> ParsedContact:
    card = parse_card(as_bytes(raw))
    uid = card.text("UID")
    if not uid:
        raise InvalidPayloadError("vCard 缺少 UID")
    version = card.text("VERSION") or "3.0"

    n_prop = card.get("N")
    n_parts = split_semicolons(n_prop.value) if n_prop is not None else []
    n_parts += [""] * 5

    emails = _fields(card, "EMAIL")
    phones = _fields(card, "TEL")
    addresses = _addresses(card)
    dates = _dates(card)
    labels = _group_labels(card)

    for field_item in emails + phones:
        if field_item.group and field_item.group in labels and not field_item.label:
            field_item.label = labels[field_item.group]
    for address in addresses:
        if address.group and address.group in labels and not address.label:
            address.label = labels[address.group]
    for contact_date in dates:
        if contact_date.group and contact_date.group in labels and not contact_date.label:
            contact_date.label = labels[contact_date.group]

    photo = card.get("PHOTO")
    photo_hash = None
    if photo is not None and photo.value:
        photo_hash = hashlib.sha256(photo.value.encode("utf-8")).hexdigest()

    categories_prop = card.get("CATEGORIES")
    categories = [
        part.strip()
        for part in (categories_prop.value.split(",") if categories_prop else [])
        if part.strip()
    ]

    x_names = tuple(sorted({prop.name for prop in card.props if prop.name.startswith("X-")}))
    custom = {
        prop.name: unescape(prop.value)
        for prop in card.props
        if prop.name.startswith("X-") and prop.name not in {"X-ABLABEL", "X-ABDATE", "X-ABUID"}
    }

    return ParsedContact(
        card=card,
        uid=uid,
        version=version,
        fn=card.text("FN"),
        family_name=n_parts[0] or None,
        given_name=n_parts[1] or None,
        additional_name=n_parts[2] or None,
        name_prefix=n_parts[3] or None,
        name_suffix=n_parts[4] or None,
        nickname=card.text("NICKNAME"),
        organization=card.text("ORG"),
        job_title=card.text("TITLE"),
        notes=card.text("NOTE"),
        emails=emails,
        phones=phones,
        addresses=addresses,
        dates=dates,
        categories=categories,
        has_photo=photo is not None and bool(photo.value),
        photo_hash=photo_hash,
        custom_fields=custom,
        x_prop_names=x_names,
    )


def parse_partial_date(value: str) -> tuple[int | None, int, int]:
    cleaned = value.strip()
    match = _DATE_RE.match(cleaned)
    if match is None:
        raise InvalidPayloadError(f"无法解析日期: {value}")
    if match.group(4):
        return None, int(match.group(4)), int(match.group(5))
    year = int(match.group(1)) if match.group(1) else None
    return year, int(match.group(2)), int(match.group(3))


def parse_contact_date(prop: VCardProp) -> tuple[int | None, int, int]:
    """解析联系人日期；X-APPLE-OMIT-YEAR 与值年份一致时去掉年。"""
    year, month, day = parse_partial_date(prop.value)
    omit = prop.param("X-APPLE-OMIT-YEAR")
    if omit is not None and year is not None and str(year) == omit.strip():
        return None, month, day
    return year, month, day


def _fields(card: VCard, name: str) -> list[ContactField]:
    result: list[ContactField] = []
    for position, prop in enumerate(card.get_all(name)):
        types = [item.lower() for item in prop.types]
        preferred = "pref" in types or prop.param("PREF") == "1"
        label = next(
            (
                item
                for item in prop.types
                if item.lower() not in {"pref", "internet", "voice", "cell"}
            ),
            None,
        )
        result.append(
            ContactField(
                value=unescape(prop.value),
                label=label,
                preferred=preferred,
                position=position,
                group=prop.group,
            )
        )
    return result


def _addresses(card: VCard) -> list[ContactAddress]:
    result: list[ContactAddress] = []
    for position, prop in enumerate(card.get_all("ADR")):
        parts = split_semicolons(prop.value) + [""] * 7
        label = next((item for item in prop.types if item.lower() not in {"pref"}), None)
        street = ";".join(part for part in parts[0:3] if part) or parts[2] or None
        result.append(
            ContactAddress(
                label=label,
                street=parts[2] or street,
                locality=parts[3] or None,
                region=parts[4] or None,
                postal_code=parts[5] or None,
                country=parts[6] or None,
                formatted=None,
                position=position,
                group=prop.group,
            )
        )
    return result


def _dates(card: VCard) -> list[ContactDate]:
    result: list[ContactDate] = []
    position = 0
    bday = card.get("BDAY")
    if bday is not None:
        year, month, day = parse_contact_date(bday)
        result.append(ContactDate("birthday", None, year, month, day, position, bday.group))
        position += 1
    anniversary = card.get("ANNIVERSARY")
    if anniversary is not None:
        year, month, day = parse_contact_date(anniversary)
        result.append(
            ContactDate("anniversary", None, year, month, day, position, anniversary.group)
        )
        position += 1
    else:
        x_anniversary = card.get("X-ANNIVERSARY")
        if x_anniversary is not None:
            year, month, day = parse_contact_date(x_anniversary)
            result.append(
                ContactDate("anniversary", None, year, month, day, position, x_anniversary.group)
            )
            position += 1
    for prop in card.get_all("X-ABDATE"):
        try:
            year, month, day = parse_contact_date(prop)
        except InvalidPayloadError:
            continue
        result.append(ContactDate("custom", None, year, month, day, position, prop.group))
        position += 1
    return result


def _group_labels(card: VCard) -> dict[str, str]:
    labels: dict[str, str] = {}
    for prop in card.props:
        if prop.name == "X-ABLABEL" and prop.group:
            labels[prop.group] = unescape(prop.value)
    return labels


def digits_only(value: str) -> str:
    return "".join(char for char in value if char.isdigit())
