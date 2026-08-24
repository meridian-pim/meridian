"""联系人 REST 模型序列化形状。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from meridian.api.schemas.common import PageOut
from meridian.api.schemas.contacts import (
    ContactDateIn,
    ContactListItemOut,
    ContactPhotoWriteOut,
    ContactValueIn,
)
from meridian.api.v1.contacts import _addresses, _channels, _dates, _list_item

pytestmark = pytest.mark.unit


def test_contact_list_item_dump_matches_legacy_dict() -> None:
    row = SimpleNamespace(
        resource_id=9,
        display_name="Ada",
        sort_name="lovelace",
        organization=None,
        nickname=None,
        notes=None,
        job_title=None,
        has_photo=False,
        collection_id=3,
        photo_hash=None,
    )
    dumped = _list_item(row).model_dump()
    assert dumped == {
        "id": 9,
        "display_name": "Ada",
        "sort_name": "lovelace",
        "organization": None,
        "nickname": None,
        "notes": None,
        "job_title": None,
        "email": None,
        "phone": None,
        "tags": [],
        "has_photo": False,
        "photo_hash": None,
        "collection_id": 3,
    }


def test_contact_list_item_includes_enriched_fields() -> None:
    row = SimpleNamespace(
        resource_id=9,
        display_name="Ada Lovelace",
        sort_name="lovelace",
        organization="Analytical Engine",
        nickname="Ada",
        notes="First programmer\nMore notes",
        job_title="Mathematician",
        has_photo=True,
        collection_id=3,
        photo_hash="abc",
    )
    dumped = _list_item(
        row,
        tags=["math", "history"],
        email="ada@example.com",
        phone="+1 555",
    ).model_dump()
    assert dumped["nickname"] == "Ada"
    assert dumped["notes"] == "First programmer\nMore notes"
    assert dumped["job_title"] == "Mathematician"
    assert dumped["email"] == "ada@example.com"
    assert dumped["phone"] == "+1 555"
    assert dumped["tags"] == ["math", "history"]


def test_contact_page_dump_preserves_cursor_envelope() -> None:
    item = ContactListItemOut(
        id=1,
        display_name=None,
        sort_name=None,
        organization=None,
        nickname=None,
        notes=None,
        job_title=None,
        email=None,
        phone=None,
        tags=[],
        has_photo=True,
        photo_hash="abc",
        collection_id=2,
    )
    page = PageOut[ContactListItemOut](items=[item], next_cursor="abc")
    assert page.model_dump() == {
        "items": [
            {
                "id": 1,
                "display_name": None,
                "sort_name": None,
                "organization": None,
                "nickname": None,
                "notes": None,
                "job_title": None,
                "email": None,
                "phone": None,
                "tags": [],
                "has_photo": True,
                "photo_hash": "abc",
                "collection_id": 2,
            }
        ],
        "next_cursor": "abc",
    }


def test_nested_contact_helpers_dump_legacy_keys() -> None:
    email = SimpleNamespace(value="a@b.test", label="work", preferred=True)
    address = SimpleNamespace(
        label=None,
        street="1 Main",
        locality="City",
        region=None,
        postal_code=None,
        country=None,
        formatted=None,
    )
    date = SimpleNamespace(kind="birthday", month=8, day=17, year=2010, label=None)
    assert _channels([email])[0].model_dump() == {
        "value": "a@b.test",
        "label": "work",
        "preferred": True,
    }
    assert _addresses([address])[0].model_dump() == {
        "label": None,
        "street": "1 Main",
        "locality": "City",
        "region": None,
        "postal_code": None,
        "country": None,
        "formatted": None,
    }
    assert _dates([date])[0].model_dump() == {
        "kind": "birthday",
        "month": 8,
        "day": 17,
        "year": 2010,
        "label": None,
    }


def test_contact_date_kind_is_closed() -> None:
    ContactDateIn(kind="custom", month=1, day=1)
    with pytest.raises(ValidationError):
        ContactDateIn.model_validate({"kind": "bday", "month": 1, "day": 1})


def test_contact_photo_write_out_is_etag_only() -> None:
    assert ContactPhotoWriteOut(etag='"abc"').model_dump() == {"etag": '"abc"'}


def test_contact_value_defaults() -> None:
    dumped = ContactValueIn(value="x").model_dump()
    assert dumped == {"value": "x", "label": None, "preferred": False}
