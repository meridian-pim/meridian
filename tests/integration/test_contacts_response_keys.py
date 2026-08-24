"""锁定联系人 REST 响应 JSON 的键，防止 response_model 改掉线上形状。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_LIST_KEYS = {
    "id",
    "display_name",
    "sort_name",
    "organization",
    "nickname",
    "notes",
    "job_title",
    "email",
    "phone",
    "tags",
    "has_photo",
    "photo_hash",
    "collection_id",
}
_WRITE_KEYS = {"id", "href", "etag", "uid"}


def _contacts_id(client: TestClient) -> int:
    listed = client.get("/api/v1/addressbooks")
    assert listed.status_code == 200, listed.text
    return int(next(item["id"] for item in listed.json()["items"] if item["slug"] == "contacts"))


def test_contact_list_and_write_json_keys(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": _contacts_id(api_client), "fn": "Key Lock"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert set(created.json()) == _WRITE_KEYS

    listed = api_client.get("/api/v1/contacts")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == {"items", "next_cursor"}
    match = next(item for item in body["items"] if item["id"] == created.json()["id"])
    assert set(match) == _LIST_KEYS
