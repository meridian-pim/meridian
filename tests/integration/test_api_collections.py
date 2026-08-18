"""REST 日历 / 通讯录集合。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration


def test_list_and_create_calendar(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    listed = api_client.get("/api/v1/calendars")
    assert listed.status_code == 200
    names = {item["slug"] for item in listed.json()["items"]}
    assert "calendar" in names
    assert "highlights" in names
    created = api_client.post(
        "/api/v1/calendars",
        json={"name": "Work", "color": "#112233"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "Work"
    assert body["color"] == "#112233"
    assert body["writable"] is True
    patched = api_client.patch(
        f"/api/v1/calendars/{body['id']}",
        json={"name": "Office"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Office"
    deleted = api_client.delete(f"/api/v1/calendars/{body['id']}", headers=headers)
    assert deleted.status_code == 204
    again = api_client.get(f"/api/v1/calendars/{body['id']}")
    assert again.status_code == 404


def test_addressbooks_and_highlights(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    books = api_client.get("/api/v1/addressbooks")
    assert books.status_code == 200
    assert any(item["slug"] == "contacts" for item in books.json()["items"])
    created = api_client.post(
        "/api/v1/addressbooks",
        json={"name": "Family"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    highlights = api_client.get(
        "/api/v1/highlights",
        params={"start": "2026-08-01T00:00:00+08:00", "end": "2026-09-01T00:00:00+08:00"},
    )
    assert highlights.status_code == 200
    assert "items" in highlights.json()


def test_calendars_require_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/calendars").status_code == 401
    assert api_client.post("/api/v1/calendars", json={"name": "X"}).status_code == 401
