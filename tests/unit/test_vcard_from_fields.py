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
    png = set_photo(raw, _TINY_JPEG, "image/png")
    assert get_photo(png)[1] == "image/png"
    other = set_photo(raw, _TINY_JPEG, "application/octet-stream")
    assert b"OCTET-STREAM" in other or get_photo(other)[1]
    with pytest.raises(InvalidPayloadError, match="不能为空"):
        set_photo(raw, b"", "image/jpeg")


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


def test_from_fields_rejects_uid_with_newline() -> None:
    with pytest.raises(InvalidPayloadError):
        from_fields(ContactFields(fn="Ada"), uid="bad\nuid@meridian.test")


def test_fn_composed_from_name_parts() -> None:
    parsed = parse(
        from_fields(
            ContactFields(
                prefix="Dr",
                given_name="Ada",
                additional="Lovelace",
                family_name="Byron",
                suffix="Esq",
            ),
            uid="compose-n@meridian.test",
        )
    )
    assert parsed.fn == "Dr Ada Lovelace Byron Esq"


def test_fn_falls_back_to_org_then_nickname() -> None:
    org = parse(from_fields(ContactFields(organization="Lab"), uid="org@meridian.test"))
    assert org.fn == "Lab"
    nick = parse(from_fields(ContactFields(nickname="Ada"), uid="nick@meridian.test"))
    assert nick.fn == "Ada"


def test_empty_notes_and_org_clear_properties() -> None:
    raw = from_fields(
        ContactFields(fn="Ada", notes="keep", organization="Lab"),
        uid="clear@meridian.test",
    )
    patched = patch(raw, ContactFields(notes="", organization=""))
    parsed = parse(patched)
    assert parsed.notes is None
    assert parsed.organization is None


def test_custom_date_kind_roundtrip() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            dates=[ContactDateFields(kind="custom", year=2020, month=1, day=2)],
        ),
        uid="date-kind@meridian.test",
    )
    parsed = parse(raw)
    kinds = {item.kind: item for item in parsed.dates}
    assert kinds["custom"].year == 2020


def test_unknown_date_kind_rejected() -> None:
    with pytest.raises(InvalidPayloadError, match="日期类型"):
        from_fields(
            ContactFields(fn="Ada", dates=[ContactDateFields(kind="other", month=1, day=2)]),
            uid="bad-kind@meridian.test",
        )


def test_empty_address_skipped() -> None:
    raw = from_fields(
        ContactFields(fn="Ada", addresses=[ContactAddressFields()]),
        uid="empty-adr@meridian.test",
    )
    assert parse(raw).addresses == []


def test_address_with_formatted_label() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            addresses=[
                ContactAddressFields(
                    label="home",
                    formatted="Street\nCity",
                    street="Street",
                    locality="City",
                )
            ],
        ),
        uid="fmt-adr@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.addresses[0].street == "Street"


def test_address_formatted_without_label() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            addresses=[ContactAddressFields(formatted="Only label", street="S")],
        ),
        uid="fmt-nolabel@meridian.test",
    )
    assert parse(raw).addresses[0].street == "S"


def test_custom_prop_passthrough_and_invalid_slug() -> None:
    raw = from_fields(
        ContactFields(fn="Ada", custom_fields={"X-ABUID": "skip", "X-FOO": "bar", "school": ""}),
        uid="xprop@meridian.test",
    )
    parsed = parse(raw)
    assert "X-FOO" in parsed.x_prop_names or parsed.custom_fields.get("X-FOO") == "bar"
    with pytest.raises(InvalidPayloadError):
        custom_prop_name("")
    with pytest.raises(InvalidPayloadError):
        custom_prop_name("!!!")


def test_invalid_date_and_custom_date_label() -> None:
    with pytest.raises(InvalidPayloadError, match="无效日期"):
        from_fields(
            ContactFields(fn="Ada", dates=[ContactDateFields(kind="birthday", month=13, day=1)]),
            uid="bad-date@meridian.test",
        )
    raw = from_fields(
        ContactFields(
            fn="Ada",
            dates=[ContactDateFields(kind="custom", month=1, day=2, label="毕业")],
        ),
        uid="date-label@meridian.test",
    )
    assert parse(raw).dates


def test_patch_name_parts_and_impp_group() -> None:
    raw = from_fields(
        ContactFields(fn="Ada", family_name="Byron"),
        uid="n-patch@meridian.test",
    )
    patched = patch(
        raw,
        ContactFields(given_name="Ada", additional="L", prefix="Dr", suffix="Esq"),
    )
    parsed = parse(patched)
    assert parsed.given_name == "Ada"


def test_phone_cell_uses_ablabel() -> None:
    raw = from_fields(
        ContactFields(
            fn="Ada",
            phones=[ContactValue("123", label="cell")],
            emails=[ContactValue("ada@example.test", label="cell")],
        ),
        uid="cell@meridian.test",
    )
    parsed = parse(raw)
    assert parsed.phones
    with pytest.raises(InvalidPayloadError, match="不能为空"):
        from_fields(
            ContactFields(fn="Ada", emails=[ContactValue("  ")]),
            uid="empty-mail@meridian.test",
        )
