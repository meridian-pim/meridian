"""集合 REST 模型序列化形状。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from meridian.api.schemas.collections import CollectionOut
from meridian.api.v1.collections_common import collection_out

pytestmark = pytest.mark.unit

_COLLECTION_KEYS = {
    "id",
    "type",
    "slug",
    "name",
    "description",
    "color",
    "display_order",
    "source_type",
    "supported_components",
    "calendar_timezone",
    "writable",
    "sync_seq",
    "dav_url",
    "compat_url",
    "resource_count",
}


def _row(**overrides: object) -> SimpleNamespace:
    data: dict[str, object] = {
        "id": 4,
        "type": "calendar",
        "slug": "work",
        "name": "Work",
        "description": None,
        "color": "#112233",
        "display_order": 1,
        "source_type": "local",
        "supported_components": ["VEVENT", "VTODO"],
        "calendar_timezone": "Asia/Shanghai",
        "is_writable": True,
        "sync_seq": 8,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def test_collection_out_dump_matches_rest_json() -> None:
    dumped = collection_out(
        _row(),
        username="loong",
        base_url="http://127.0.0.1:8000",
        resource_count=3,
    ).model_dump()
    assert set(dumped) == _COLLECTION_KEYS
    assert dumped["type"] == "calendar"
    assert dumped["source_type"] == "local"
    assert dumped["writable"] is True
    # 集合的变更令牌是 sync_seq，不是 etag；不能再出现一个恒为 null 的 etag 键。
    assert "etag" not in dumped
    assert dumped["resource_count"] == 3
    assert dumped["dav_url"] == "http://127.0.0.1:8000/dav/calendars/loong/work/"
    assert dumped["compat_url"] == "http://127.0.0.1:8000/compat/calendars/loong/work/"
    assert dumped["supported_components"] == ["VEVENT", "VTODO"]


def test_addressbook_urls_use_addressbooks_home() -> None:
    dumped = collection_out(
        _row(type="addressbook", slug="contacts", is_writable=True),
        username="loong",
        base_url="https://cal.example",
        resource_count=0,
    ).model_dump()
    assert dumped["dav_url"] == "https://cal.example/dav/addressbooks/loong/contacts/"
    assert dumped["compat_url"] == "https://cal.example/compat/addressbooks/loong/contacts/"


def test_source_type_is_closed() -> None:
    CollectionOut(
        id=1,
        type="calendar",
        slug="x",
        name="x",
        description=None,
        color=None,
        display_order=0,
        source_type="generated",
        supported_components=["VEVENT"],
        calendar_timezone=None,
        writable=False,
        sync_seq=0,
        dav_url="http://x/dav/calendars/u/x/",
        compat_url="http://x/compat/calendars/u/x/",
        resource_count=0,
    )
    payload = {
        "id": 1,
        "type": "calendar",
        "slug": "x",
        "name": "x",
        "description": None,
        "color": None,
        "display_order": 0,
        "source_type": "readonly",
        "supported_components": [],
        "calendar_timezone": None,
        "writable": False,
        "sync_seq": 0,
        "dav_url": "http://x/dav/calendars/u/x/",
        "compat_url": "http://x/compat/calendars/u/x/",
        "resource_count": 0,
    }
    with pytest.raises(ValidationError):
        CollectionOut.model_validate(payload)
