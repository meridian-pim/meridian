"""当前用户资料与改密。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import csrf_headers, login

pytestmark = pytest.mark.integration


def test_patch_me_partial_update(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    full = api_client.patch(
        "/api/v1/me",
        headers=headers,
        json={
            "display_name": "新名字",
            "email": "user@example.com",
            "default_tzid": "UTC",
            "week_start": 7,
        },
    )
    assert full.status_code == 200, full.text
    user = full.json()["user"]
    assert full.json()["csrf_token"]
    assert user["display_name"] == "新名字"
    assert user["email"] == "user@example.com"
    assert user["default_tzid"] == "UTC"
    assert user["week_start"] == 7
    assert user["username"] == api_account[0]

    partial = api_client.patch(
        "/api/v1/me",
        headers=csrf_headers(api_client),
        json={"display_name": "只改名"},
    )
    assert partial.status_code == 200, partial.text
    user = partial.json()["user"]
    assert user["display_name"] == "只改名"
    assert user["email"] == "user@example.com"
    assert user["default_tzid"] == "UTC"
    assert user["week_start"] == 7

    cleared = api_client.patch(
        "/api/v1/me",
        headers=csrf_headers(api_client),
        json={"email": ""},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["user"]["email"] is None
    assert cleared.json()["user"]["display_name"] == "只改名"


def test_patch_me_rejects_invalid_tzid(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    response = api_client.patch(
        "/api/v1/me",
        headers=headers,
        json={"default_tzid": "Not/AZone"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_payload"


def test_patch_me_rejects_invalid_week_start(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    for value in (0, 8, -1):
        response = api_client.patch(
            "/api/v1/me",
            headers=headers,
            json={"week_start": value},
        )
        assert response.status_code == 400, response.text
        assert response.json()["error"]["code"] == "invalid_payload"


def test_me_writes_require_csrf(api_client: TestClient, api_account: tuple[str, str]) -> None:
    login(api_client, api_account)
    patched = api_client.patch("/api/v1/me", json={"display_name": "无 CSRF"})
    assert patched.status_code == 403
    assert patched.json()["error"]["code"] == "permission_denied"
    changed = api_client.post(
        "/api/v1/me/password",
        json={"current_password": api_account[1], "new_password": "changed-pw"},
    )
    assert changed.status_code == 403
    assert changed.json()["error"]["code"] == "permission_denied"


def test_change_password_rejects_wrong_current(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    response = api_client.post(
        "/api/v1/me/password",
        headers=headers,
        json={"current_password": "wrong-password", "new_password": "changed-pw"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_payload"
    assert api_client.get("/api/v1/auth/me").status_code == 200


def test_change_password_invalidates_other_sessions(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, password = api_account
    login(api_client, api_account)
    other_session = api_client.cookies.get("meridian_session")
    assert other_session
    headers = login(api_client, (username, password))
    changed = api_client.post(
        "/api/v1/me/password",
        headers=headers,
        json={"current_password": password, "new_password": "changed-pw"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["user"]["username"] == username
    assert changed.json()["csrf_token"]
    assert api_client.get("/api/v1/auth/me").status_code == 200
    api_client.cookies.set("meridian_session", other_session)
    assert api_client.get("/api/v1/auth/me").status_code == 401
