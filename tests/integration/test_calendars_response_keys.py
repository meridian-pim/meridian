"""锁定日历 / 通讯录 REST 响应 JSON 的键。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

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


def test_calendar_and_addressbook_json_keys(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    listed = api_client.get("/api/v1/calendars")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == {"items", "next_cursor"}
    assert body["items"]
    for item in body["items"]:
        assert set(item) == _COLLECTION_KEYS
        assert item["source_type"] in {"local", "external", "generated"}
        assert item["type"] == "calendar"

    created = api_client.post(
        "/api/v1/calendars",
        json={"name": "Key Lock Cal"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert set(created.json()) == _COLLECTION_KEYS

    books = api_client.get("/api/v1/addressbooks")
    assert books.status_code == 200, books.text
    for item in books.json()["items"]:
        assert set(item) == _COLLECTION_KEYS
        assert item["type"] == "addressbook"
        assert item["source_type"] in {"local", "external", "generated"}
