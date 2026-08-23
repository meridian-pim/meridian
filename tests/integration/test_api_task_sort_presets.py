"""REST /api/v1/task-sort-presets：CRUD、默认唯一、跨用户 404。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_KEYS = [{"field": "priority", "dir": "asc"}, {"field": "start", "dir": "desc"}]


async def _create_account(settings: Settings) -> tuple[str, str]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    username = f"api-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
        return username, password
    finally:
        await engine.dispose()


@pytest.fixture
async def other_api_account(
    integration_settings: Settings, migrated_database: None
) -> tuple[str, str]:
    del migrated_database
    return await _create_account(integration_settings)


def test_task_sort_presets_require_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/task-sort-presets").status_code == 401


def test_create_list_patch_delete(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "高优先", "keys": _KEYS},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    preset_id = body["id"]
    assert body["name"] == "高优先"
    assert body["keys"] == _KEYS
    assert body["is_default"] is False

    listed = api_client.get("/api/v1/task-sort-presets")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [preset_id]

    got = api_client.get(f"/api/v1/task-sort-presets/{preset_id}")
    assert got.status_code == 200
    assert got.json()["id"] == preset_id

    patched = api_client.patch(
        f"/api/v1/task-sort-presets/{preset_id}",
        headers=headers,
        json={"name": "改名", "keys": [{"field": "end", "dir": "asc"}]},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "改名"
    assert patched.json()["keys"] == [{"field": "end", "dir": "asc"}]

    deleted = api_client.delete(f"/api/v1/task-sort-presets/{preset_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert api_client.get(f"/api/v1/task-sort-presets/{preset_id}").status_code == 404


def test_default_unique_and_delete_does_not_auto_pick(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    first = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "A", "keys": _KEYS, "is_default": True},
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    assert first.json()["is_default"] is True

    second = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "B", "keys": _KEYS, "is_default": True},
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]
    assert second.json()["is_default"] is True
    assert api_client.get(f"/api/v1/task-sort-presets/{first_id}").json()["is_default"] is False

    patched = api_client.patch(
        f"/api/v1/task-sort-presets/{first_id}",
        headers=headers,
        json={"is_default": True},
    )
    assert patched.status_code == 200
    assert patched.json()["is_default"] is True
    assert api_client.get(f"/api/v1/task-sort-presets/{second_id}").json()["is_default"] is False

    deleted = api_client.delete(f"/api/v1/task-sort-presets/{first_id}", headers=headers)
    assert deleted.status_code == 204
    leftover = api_client.get(f"/api/v1/task-sort-presets/{second_id}").json()
    assert leftover["is_default"] is False


def test_invalid_keys_and_duplicate_name(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    bad = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "x", "keys": [{"field": "nope", "dir": "asc"}]},
    )
    assert bad.status_code == 422

    first = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "同名", "keys": _KEYS},
    )
    assert first.status_code == 201, first.text
    dup = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "同名", "keys": _KEYS},
    )
    assert dup.status_code == 409, dup.text


def test_cross_user_404(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/task-sort-presets",
        headers=headers,
        json={"name": "mine", "keys": _KEYS},
    )
    assert created.status_code == 201, created.text
    preset_id = created.json()["id"]

    login(api_client, other_api_account)
    assert api_client.get(f"/api/v1/task-sort-presets/{preset_id}").status_code == 404
    assert (
        api_client.patch(
            f"/api/v1/task-sort-presets/{preset_id}",
            headers=login(api_client, other_api_account),
            json={"name": "stolen"},
        ).status_code
        == 404
    )
    assert (
        api_client.delete(
            f"/api/v1/task-sort-presets/{preset_id}",
            headers=login(api_client, other_api_account),
        ).status_code
        == 404
    )
    listed = api_client.get("/api/v1/task-sort-presets")
    assert listed.status_code == 200
    assert listed.json()["items"] == []
