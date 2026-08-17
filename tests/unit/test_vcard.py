"""vCard 解析、版本转换、Apple 样本往返。"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.vcard.canonical import canonical_bytes
from meridian.formats.vcard.merge import compat_project, merge
from meridian.formats.vcard.parse import digits_only, parse, parse_partial_date
from meridian.formats.vcard.serialize import serialize
from meridian.formats.vcard.structure import parse_card, parse_line
from meridian.formats.vcard.version import to_version

pytestmark = pytest.mark.unit


def test_grouped_apple_contact(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("apple-contact-grouped.vcf")
    parsed = parse(raw)
    assert parsed.fn == "Alice Zhang"
    assert parsed.family_name == "Zhang"
    assert parsed.emails[0].value == "alice@example.com"
    assert parsed.emails[0].label == "_$!<Home>!$_"
    assert parsed.phones[0].value.startswith("+86")
    custom_dates = [item for item in parsed.dates if item.kind == "custom"]
    assert custom_dates
    assert custom_dates[0].year == 2010
    assert custom_dates[0].month == 6
    assert custom_dates[0].day == 1
    assert custom_dates[0].label == "_$!<Anniversary>!$_"
    assert "X-ABUID" in parsed.x_prop_names
    again = parse(serialize(parsed.card))
    assert again.emails[0].value == parsed.emails[0].value
    assert again.phones[0].group == parsed.phones[0].group


def test_bday_without_year_and_photo(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("apple-contact-bday-photo.vcf")
    parsed = parse(raw)
    bday = next(item for item in parsed.dates if item.kind == "birthday")
    assert bday.year is None
    assert bday.month == 8
    assert bday.day == 17
    assert parsed.has_photo
    assert parsed.photo_hash is not None
    assert len(parsed.photo_hash) == 64


def test_version_3_to_4_bday_and_kind(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("apple-contact-bday-photo.vcf")
    converted = to_version(raw, "4.0")
    parsed = parse(converted)
    assert parsed.version == "4.0"
    assert parsed.card.get("KIND") is not None
    bday = parsed.card.get("BDAY")
    assert bday is not None
    assert bday.value == "--0817"
    back = parse(to_version(converted, "3.0"))
    assert back.version == "3.0"
    assert back.card.get("KIND") is None


def test_compat_merge_keeps_x_abuid(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = canonical_bytes(vcf_fixture("apple-contact-grouped.vcf"))
    merged = raw
    for _ in range(20):
        client = compat_project(merged)
        assert b"X-ABUID" not in client
        merged = merge(merged, client, "legacy")
    parsed = parse(merged)
    assert "X-ABUID" in parsed.x_prop_names
    assert parsed.emails[0].value == "alice@example.com"


def test_missing_uid_and_partial_dates() -> None:
    with pytest.raises(InvalidPayloadError):
        parse(b"BEGIN:VCARD\nVERSION:3.0\nFN:NoUid\nEND:VCARD\n")
    assert parse_partial_date("--0817") == (None, 8, 17)
    assert parse_partial_date("1990-08-17") == (1990, 8, 17)
    assert parse_partial_date("19900817") == (1990, 8, 17)
    with pytest.raises(InvalidPayloadError):
        parse_partial_date("not-a-date")
    assert digits_only("+1 (555) 0100") == "15550100"


def test_anniversary_adr_and_version_edges() -> None:
    raw = b"""BEGIN:VCARD
VERSION:3.0
UID:ada@x
FN:Ada Lovelace
ADR:;;Street;City;ST;10000;UK
ANNIVERSARY:2010-06-01
BDAY:1990-08-17
END:VCARD
"""
    parsed = parse(raw)
    assert parsed.addresses[0].locality == "City"
    assert parsed.addresses[0].street == "Street"
    kinds = {item.kind for item in parsed.dates}
    assert "anniversary" in kinds
    assert "birthday" in kinds

    same = to_version(raw, "3.0")
    assert parse(same).version == "3.0"
    with pytest.raises(InvalidPayloadError):
        to_version(raw, "2.1")

    as_four = to_version(raw, "4.0")
    four = parse(as_four)
    assert four.version == "4.0"
    assert four.card.get("KIND") is not None
    bday = four.card.get("BDAY")
    assert bday is not None
    assert bday.value == "19900817"
    assert four.card.get("ANNIVERSARY") is not None

    back = parse(to_version(as_four, "3.0"))
    assert back.version == "3.0"
    assert back.card.get("KIND") is None
    assert any(prop.name == "X-ABDATE" for prop in back.card.props)


def test_merge_incoming_x_prop(vcf_fixture: Callable[[str], bytes]) -> None:
    old = canonical_bytes(vcf_fixture("apple-contact-grouped.vcf"))
    new = old.replace(b"END:VCARD", b"X-FOO:bar\r\nEND:VCARD")
    merged = merge(old, new, "legacy")
    parsed = parse(merged)
    assert parsed.custom_fields.get("X-FOO") == "bar"


def test_vcard_structure_errors_and_types() -> None:
    with pytest.raises(InvalidPayloadError):
        parse_card(b"")
    with pytest.raises(InvalidPayloadError):
        parse_card(b"BEGIN:FOO\nEND:FOO\n")
    with pytest.raises(InvalidPayloadError):
        parse_card(b"BEGIN:VCARD\nUID:x\n")
    with pytest.raises(InvalidPayloadError):
        parse_line("NOCOLON")
    tel = parse_line("TEL;TYPE=VOICE,CELL;PREF:123")
    assert "VOICE" in tel.types
    assert "CELL" in tel.types


def test_version_promote_without_abdate_and_demote_with_one() -> None:
    three = b"""BEGIN:VCARD
VERSION:3.0
UID:z@x
FN:Z
BDAY:19900101
END:VCARD
"""
    four = to_version(three, "4.0")
    assert parse(four).card.get("ANNIVERSARY") is None
    both = b"""BEGIN:VCARD
VERSION:4.0
UID:z@x
FN:Z
ANNIVERSARY:20100601
item1.X-ABDATE:2010-06-01
END:VCARD
"""
    back = to_version(both, "3.0")
    card = parse(back).card
    assert card.get("ANNIVERSARY") is None
    assert card.get("X-ABDATE") is not None


@pytest.mark.parametrize(
    "filename",
    (
        "apple-contact-grouped.vcf",
        "apple-contact-bday-photo.vcf",
    ),
)
def test_apple_vcf_serialize_equals_canonical(
    vcf_fixture: Callable[[str], bytes], filename: str
) -> None:
    raw = vcf_fixture(filename)
    assert serialize(parse(raw).card) == canonical_bytes(raw)


def test_large_photo_parse_and_byte_roundtrip(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("apple-contact-large-photo.vcf")
    assert len(raw) >= 64 * 1024
    parsed = parse(raw)
    assert parsed.has_photo is True
    assert parsed.photo_hash is not None
    assert len(parsed.photo_hash) == 64
    assert serialize(parsed.card) == canonical_bytes(raw)
    assert parse(raw).photo_hash == parsed.photo_hash
