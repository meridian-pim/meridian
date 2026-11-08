"""SSE live endpoint auth."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_live_requires_auth(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/live")
    assert response.status_code == 401


def test_live_rejects_other_session_user(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, password = api_account
    response = api_client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    user_id = response.json()["user"]["id"]
    assert api_client.get(f"/api/v1/live?expected_user={user_id + 1}").status_code == 401
