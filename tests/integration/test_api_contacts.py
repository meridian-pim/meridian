"""REST 联系人 CRUD 与 PHOTO。"""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAA"
    "AAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)


def _contacts_id(client: TestClient) -> int:
    listed = client.get("/api/v1/addressbooks")
    assert listed.status_code == 200, listed.text
    return int(next(item["id"] for item in listed.json()["items"] if item["slug"] == "contacts"))


def test_create_list_get_by_id_and_uid(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    book_id = _contacts_id(api_client)
    created = api_client.post(
        "/api/v1/contacts",
        json={
            "addressbook_id": book_id,
            "fn": "Ada",
            "emails": [{"value": "ada@example.test"}],
            "phones": [{"value": "+1 555 0100"}],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    contact_id = body["id"]
    uid = body["uid"]
    assert uid
    assert body["href"]
    assert body["etag"]

    listed = api_client.get("/api/v1/contacts")
    assert listed.status_code == 200, listed.text
    names = {item["display_name"] for item in listed.json()["items"]}
    assert "Ada" in names

    detail = api_client.get(f"/api/v1/contacts/{contact_id}")
    assert detail.status_code == 200, detail.text
    shown = detail.json()
    assert shown["fn"] == "Ada"
    assert shown["etag"] == body["etag"]
    assert any(item["value"] == "ada@example.test" for item in shown["emails"])
    assert any(item["value"] == "+1 555 0100" for item in shown["phones"])

    by_uid = api_client.get(f"/api/v1/contacts/uid:{uid}")
    assert by_uid.status_code == 200, by_uid.text
    assert by_uid.json()["id"] == contact_id
    assert by_uid.json()["uid"] == uid


def test_patch_organization(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": _contacts_id(api_client), "fn": "Ada"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    contact_id = created.json()["id"]
    patched = api_client.patch(
        f"/api/v1/contacts/{contact_id}",
        json={"organization": "Analytical Engines"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    shown = api_client.get(f"/api/v1/contacts/{contact_id}")
    assert shown.status_code == 200, shown.text
    assert shown.json()["organization"] == "Analytical Engines"


def test_photo_put_get_delete(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": _contacts_id(api_client), "fn": "Photo Person"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    contact_id = created.json()["id"]
    uploaded = api_client.put(
        f"/api/v1/contacts/{contact_id}/photo",
        content=_TINY_JPEG,
        headers={**headers, "Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["etag"]

    photo = api_client.get(f"/api/v1/contacts/{contact_id}/photo")
    assert photo.status_code == 200, photo.text
    assert photo.content == _TINY_JPEG
    assert photo.headers["content-type"].startswith("image/jpeg")

    deleted = api_client.delete(f"/api/v1/contacts/{contact_id}/photo", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/contacts/{contact_id}/photo")
    assert missing.status_code == 404


def test_hashtag_stripped_from_fn(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": _contacts_id(api_client), "fn": "Ada #math"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    shown = api_client.get(f"/api/v1/contacts/{created.json()['id']}")
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["fn"] == "Ada"
    assert "#" not in (body["fn"] or "")
    assert "math" in {item.casefold() for item in body["categories"]}


def test_delete_then_trash(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": _contacts_id(api_client), "fn": "Ada"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    contact_id = created.json()["id"]
    uid = created.json()["uid"]
    deleted = api_client.delete(f"/api/v1/contacts/{contact_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert api_client.get(f"/api/v1/contacts/{contact_id}").status_code == 404
    trashed = api_client.get("/api/v1/trash", params={"type": "contact"})
    assert trashed.status_code == 200, trashed.text
    items = trashed.json()["items"]
    assert any(item["id"] == contact_id and item["type"] == "contact" for item in items)
    assert any(item["uid"] == uid for item in items)


def test_contacts_require_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/contacts").status_code == 401
    assert (
        api_client.post("/api/v1/contacts", json={"addressbook_id": 1, "fn": "Ada"}).status_code
        == 401
    )


def test_custom_fields_round_trip(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/contacts",
        json={
            "addressbook_id": _contacts_id(api_client),
            "fn": "Ada",
            "custom_fields": {"X-GITHUB": "ada-lovelace", "school": "Cambridge"},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    shown = api_client.get(f"/api/v1/contacts/{created.json()['id']}")
    assert shown.status_code == 200, shown.text
    fields = shown.json()["custom_fields"]
    assert fields["X-GITHUB"] == "ada-lovelace"
    assert fields["X-MERIDIAN-CUSTOM-SCHOOL"] == "Cambridge"
