"""vCard 解析、版本转换、Apple 样本往返。"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.vcard import select_props
from meridian.formats.vcard.canonical import canonical_bytes
from meridian.formats.vcard.merge import compat_project, merge
from meridian.formats.vcard.parse import (
    digits_only,
    parse,
    parse_partial_date,
    unstructured_properties,
)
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
    back_bday = back.card.get("BDAY")
    assert back_bday is not None
    assert back_bday.value == "1604-08-17"
    assert back_bday.param("X-APPLE-OMIT-YEAR") == "1604"


def test_compat_merge_keeps_x_abuid(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = canonical_bytes(vcf_fixture("apple-contact-grouped.vcf")).replace(
        b"END:VCARD",
        b"CATEGORIES:family,work\r\nPHOTO;VALUE=URI:https://example.com/p.jpg\r\nEND:VCARD",
    )
    merged = raw
    for _ in range(20):
        client = compat_project(merged)
        assert b"X-ABUID" not in client
        assert b"PHOTO" not in client
        merged = merge(merged, client, "legacy")
    parsed = parse(merged)
    assert "X-ABUID" in parsed.x_prop_names
    assert parsed.has_photo is True
    assert parsed.categories == ["family", "work"]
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
        "photo-uri.vcf",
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


def test_rejects_concatenated_vcards() -> None:
    raw = (
        b"BEGIN:VCARD\nVERSION:3.0\nUID:a@x\nFN:A\nEND:VCARD\n"
        b"BEGIN:VCARD\nVERSION:3.0\nUID:b@x\nFN:B\nEND:VCARD\n"
    )
    with pytest.raises(InvalidPayloadError, match="只允许单一 vCard"):
        parse_card(raw)


def test_x_anniversary_roundtrip_with_4() -> None:
    three = b"""BEGIN:VCARD
VERSION:3.0
UID:ann@x
FN:Ann
X-ANNIVERSARY:2010-06-01
END:VCARD
"""
    parsed = parse(three)
    kinds = [item.kind for item in parsed.dates]
    assert kinds.count("anniversary") == 1
    anniversary = next(item for item in parsed.dates if item.kind == "anniversary")
    assert anniversary.year == 2010
    assert anniversary.month == 6
    assert anniversary.day == 1

    as_four = to_version(three, "4.0")
    four = parse(as_four)
    assert four.version == "4.0"
    assert four.card.get("ANNIVERSARY") is not None
    assert four.card.get("X-ANNIVERSARY") is None
    assert [item.kind for item in four.dates].count("anniversary") == 1

    both = b"""BEGIN:VCARD
VERSION:3.0
UID:ann@x
FN:Ann
ANNIVERSARY:2010-06-01
X-ANNIVERSARY:1999-01-01
END:VCARD
"""
    assert [item.kind for item in parse(both).dates].count("anniversary") == 1
    promoted = parse(to_version(both, "4.0"))
    assert promoted.card.get("X-ANNIVERSARY") is None
    ann_prop = promoted.card.get("ANNIVERSARY")
    assert ann_prop is not None
    assert "20100601" in ann_prop.value or "2010-06-01" in ann_prop.value

    back = parse(to_version(as_four, "3.0"))
    assert back.version == "3.0"
    assert back.card.get("ANNIVERSARY") is None
    x_ann = back.card.get("X-ANNIVERSARY")
    assert x_ann is not None
    assert x_ann.value == "2010-06-01"
    assert back.card.get("X-ABDATE") is not None


def test_photo_uri_fixture(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("photo-uri.vcf")
    parsed = parse(raw)
    photo = parsed.card.get("PHOTO")
    assert photo is not None
    assert photo.value == "https://example.com/p.jpg"
    assert parsed.has_photo is True
    assert parsed.photo_hash is not None
    assert len(parsed.photo_hash) == 64
    assert serialize(parsed.card) == canonical_bytes(raw)


def test_select_props_subset_and_grouped_label(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("apple-contact-bday-photo.vcf")
    subset = select_props(raw, frozenset({"UID", "FN", "REV"}))
    selected = parse(subset)
    names = {prop.name for prop in selected.card.props}
    assert "VERSION" in names
    assert "UID" in names
    assert "FN" in names
    assert "PHOTO" not in names
    assert "NOTE" not in names

    grouped = vcf_fixture("apple-contact-grouped.vcf")
    with_tel = parse_card(select_props(grouped, frozenset({"TEL"})))
    tel_names = {prop.name for prop in with_tel.props}
    assert "TEL" in tel_names
    assert "X-ABLABEL" in tel_names
    assert "EMAIL" not in tel_names
    labels = with_tel.get_all("X-ABLABEL")
    assert labels
    assert all(prop.group == "item2" for prop in labels)


def test_unknown_x_props_kept_until_select(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("unknown-x-props.vcf")
    parsed = parse(raw)
    expected = {f"X-FOO-{index}" for index in range(1, 11)}
    assert expected <= set(parsed.x_prop_names)
    assert expected <= set(parsed.custom_fields)
    names = {item.name: item.value for item in unstructured_properties(parsed)}
    expected_values = {
        f"X-FOO-{index}": value
        for index, value in enumerate(
            ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
            start=1,
        )
    }
    assert names == expected_values
    dropped = parse(select_props(raw, frozenset({"UID", "FN"})))
    remaining = {prop.name for prop in dropped.card.props}
    assert remaining.isdisjoint(expected)
    assert "FN" in remaining
    assert "UID" in remaining


def test_generated_large_photo_roundtrip() -> None:
    photo = "A" * 520_000
    raw = (
        "BEGIN:VCARD\n"
        "VERSION:3.0\n"
        "UID:big-photo@meridian.test\n"
        "FN:Big Photo\n"
        f"PHOTO;ENCODING=b;TYPE=JPEG:{photo}\n"
        "END:VCARD\n"
    ).encode()
    parsed = parse(raw)
    assert parsed.has_photo is True
    assert parsed.photo_hash is not None
    assert serialize(parsed.card) == canonical_bytes(raw)


def test_apple_omit_year_parse(vcf_fixture: Callable[[str], bytes]) -> None:
    parsed = parse(vcf_fixture("apple-contact-omit-year.vcf"))
    bday = next(item for item in parsed.dates if item.kind == "birthday")
    assert bday.year is None
    assert bday.month == 6
    assert bday.day == 20


def test_bare_1604_bday_keeps_year() -> None:
    parsed = parse(b"BEGIN:VCARD\nVERSION:3.0\nUID:y@x\nFN:Y\nBDAY:1604-06-20\nEND:VCARD\n")
    bday = next(item for item in parsed.dates if item.kind == "birthday")
    assert bday.year == 1604
    assert bday.month == 6
    assert bday.day == 20


def test_omit_year_mismatch_keeps_value_year() -> None:
    parsed = parse(
        b"BEGIN:VCARD\nVERSION:3.0\nUID:y@x\nFN:Y\n"
        b"BDAY;X-APPLE-OMIT-YEAR=1604:1990-06-20\nEND:VCARD\n"
    )
    bday = next(item for item in parsed.dates if item.kind == "birthday")
    assert bday.year == 1990


def test_v4_native_bday_without_year() -> None:
    parsed = parse(b"BEGIN:VCARD\nVERSION:4.0\nUID:n@x\nFN:N\nBDAY:--0620\nEND:VCARD\n")
    bday = next(item for item in parsed.dates if item.kind == "birthday")
    assert bday.year is None
    assert bday.month == 6
    assert bday.day == 20


def test_omit_year_3_to_4_drops_param(vcf_fixture: Callable[[str], bytes]) -> None:
    as_four = parse(to_version(vcf_fixture("apple-contact-omit-year.vcf"), "4.0"))
    bday = as_four.card.get("BDAY")
    assert bday is not None
    assert bday.value == "--0620"
    assert bday.param("X-APPLE-OMIT-YEAR") is None
    parsed = next(item for item in as_four.dates if item.kind == "birthday")
    assert parsed.year is None


def test_v4_no_year_bday_to_3_omit_year() -> None:
    three = parse(
        to_version(b"BEGIN:VCARD\nVERSION:4.0\nUID:n@x\nFN:N\nBDAY:--0817\nEND:VCARD\n", "3.0")
    )
    bday = three.card.get("BDAY")
    assert bday is not None
    assert bday.value == "1604-08-17"
    assert bday.param("X-APPLE-OMIT-YEAR") == "1604"


def test_x_abdate_omit_year_is_yearless() -> None:
    parsed = parse(
        b"BEGIN:VCARD\nVERSION:3.0\nUID:c@x\nFN:C\n"
        b"item1.X-ABDATE;X-APPLE-OMIT-YEAR=1604:1604-03-15\n"
        b"item1.X-ABLABEL:Custom\nEND:VCARD\n"
    )
    custom = next(item for item in parsed.dates if item.kind == "custom")
    assert custom.year is None
    assert custom.month == 3
    assert custom.day == 15
