"""结构化字段 → vCard、PATCH 保 X-*、PHOTO 读写。"""

from __future__ import annotations

import base64
from collections.abc import Callable

import pytest

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.contacts.schemas import (
    ContactAddressFields,
    ContactDateFields,
    ContactFields,
    ContactValue,
)
from meridian.domain.contacts.write import prepare_contact_fields
from meridian.formats.vcard.from_fields import custom_prop_name, from_fields
from meridian.formats.vcard.parse import parse
from meridian.formats.vcard.patch import patch
from meridian.formats.vcard.serialize import get_photo, remove_photo, set_photo

pytestmark = pytest.mark.unit

_TINY_JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAA"
    "AAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)
_TINY_JPEG = base64.b64decode(_TINY_JPEG_B64)


def test_from_fields_parses_fn_email_phone() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada Lovelace",
            family_name="Lovelace",
            given_name="Ada",
            emails=[ContactValue("ada@example.test", label="work", preferred=True)],
            phones=[ContactValue("+1 (555) 0100", label="mobile", preferred=True)],
        ),
        uid="ada@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.uid == "ada@meridian.test"
    assert parsed.fn == "Ada Lovelace"
    assert parsed.family_name == "Lovelace"
    assert parsed.given_name == "Ada"
    assert parsed.emails[0].value == "ada@example.test"
    assert parsed.emails[0].preferred is True
    assert parsed.phones[0].value == "+1 (555) 0100"


def test_hashtag_stripped_from_fn_and_merged_into_categories() -> None:
    raw = from_fields(
        prepare_contact_fields(
            ContactFields(fn="Ada Lovelace #work #family", notes="Hi #note-tag")
        ),
        uid="tags@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.fn == "Ada Lovelace"
    assert parsed.notes == "Hi"
    assert "#" not in (parsed.fn or "")
    names = {item.casefold() for item in parsed.categories}
    assert names == {"work", "family", "note-tag"}


def test_custom_fields_roundtrip_via_parse() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            custom_fields={"X-GITHUB": "ada-lovelace", "school": "Cambridge"},
        ),
        uid="custom@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.custom_fields["X-GITHUB"] == "ada-lovelace"
    assert parsed.custom_fields[custom_prop_name("school")] == "Cambridge"
    assert custom_prop_name("school") == "X-MERIDIAN-CUSTOM-SCHOOL"


def test_patch_one_field_keeps_unknown_x_props(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("unknown-x-props.vcf")
    patched = patch(raw, ContactFields(fn="Patched Name"))
    parsed = parse(patched)
    assert parsed.fn == "Patched Name"
    expected = {f"X-FOO-{index}" for index in range(1, 11)}
    assert expected <= set(parsed.x_prop_names)
    assert expected <= set(parsed.custom_fields)
    assert parsed.uid == "unknown-x-props@meridian.test"


def test_patch_keeps_groups_and_photo(vcf_fixture: Callable[[str], bytes]) -> None:
    grouped = parse(patch(vcf_fixture("apple-contact-grouped.vcf"), ContactFields(fn="Alice")))
    assert grouped.fn == "Alice"
    assert grouped.emails[0].group == "item1"
    assert grouped.phones[0].group == "item2"
    assert "X-ABUID" in grouped.x_prop_names

    with_photo = parse(
        patch(vcf_fixture("apple-contact-bday-photo.vcf"), ContactFields(nickname="Bobby"))
    )
    assert with_photo.nickname == "Bobby"
    assert with_photo.has_photo is True
    bday = next(item for item in with_photo.dates if item.kind == "birthday")
    assert bday.year is None
    assert bday.month == 8
    assert bday.day == 17


def test_photo_set_get_remove_roundtrip(vcf_fixture: Callable[[str], bytes]) -> None:
    raw = vcf_fixture("unknown-x-props.vcf")
    with pytest.raises(NotFoundError):
        get_photo(raw)
    written = set_photo(raw, _TINY_JPEG, "image/jpeg")
    data, mime = get_photo(written)
    assert data == _TINY_JPEG
    assert mime == "image/jpeg"
    parsed = parse(written)
    assert parsed.has_photo is True
    photo = parsed.card.get("PHOTO")
    assert photo is not None
    assert photo.param("ENCODING") == "b"
    assert photo.param("TYPE") == "JPEG"
    assert expected_x(written)
    cleared = remove_photo(written)
    assert parse(cleared).has_photo is False
    with pytest.raises(NotFoundError):
        get_photo(cleared)


def expected_x(raw: bytes) -> bool:
    parsed = parse(raw)
    return {f"X-FOO-{index}" for index in range(1, 11)} <= set(parsed.x_prop_names)


def test_get_photo_rejects_uri(vcf_fixture: Callable[[str], bytes]) -> None:
    with pytest.raises(InvalidPayloadError, match="URI"):
        get_photo(vcf_fixture("photo-uri.vcf"))


def test_dates_and_address_roundtrip() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            addresses=[
                ContactAddressFields(
                    label="home",
                    street="Street",
                    locality="City",
                    region="ST",
                    postal_code="10000",
                    country="UK",
                )
            ],
            dates=[
                ContactDateFields(kind="birthday", month=8, day=17),
                ContactDateFields(kind="anniversary", year=2010, month=6, day=1),
            ],
        ),
        uid="dates@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.addresses[0].street == "Street"
    assert parsed.addresses[0].locality == "City"
    kinds = {item.kind: item for item in parsed.dates}
    assert kinds["birthday"].year is None
    assert kinds["birthday"].month == 8
    assert kinds["anniversary"].year == 2010


def test_fn_cr_does_not_inject_note_property() -> None:
    raw = from_fields(ContactFields(fn="Ada\rNOTE:injected"), uid="cr@meridian.test")
    parsed = parse(raw)
    assert parsed.fn is not None
    assert "injected" in (parsed.fn or "")
    assert parsed.notes is None
    assert b"\rNOTE:" not in raw.replace(b"\r\n", b"")


def test_custom_prop_name_rejects_cr() -> None:
    with pytest.raises(InvalidPayloadError):
        custom_prop_name("X-FOO\rNOTE")
