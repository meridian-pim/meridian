"""管理端跨用户集合一览。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration


@pytest.fixture
async def admin_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"admin-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
                is_admin=True,
            )
        return username, password
    finally:
        await engine.dispose()


def _listen_selects(client: TestClient) -> tuple[list[str], Any, Callable[..., Any]]:
    engine = cast(AsyncEngine, cast(Any, client.app).state.engine)
    statements: list[str] = []
    sync_engine = engine.sync_engine

    def before_cursor_execute(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del conn, cursor, parameters, context, executemany
        if statement.lstrip().lower().startswith("select"):
            statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", before_cursor_execute)
    return statements, sync_engine, before_cursor_execute


def test_admin_collections_include_owner_and_counts(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    listed = api_client.get("/api/v1/admin/collections")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert items
    mine = [item for item in items if item["owner_username"] == admin_account[0]]
    assert len(mine) >= 3
    slugs = {item["slug"] for item in mine}
    assert "calendar" in slugs
    assert "contacts" in slugs
    sample = mine[0]
    assert sample["dav_url"].startswith("http")
    assert "/dav/" in sample["dav_url"]
    assert "/compat/" in sample["compat_url"]
    assert sample["resource_count"] >= 0
    assert sample["type"] in {"calendar", "addressbook"}
    assert sample["source_type"] in {"local", "external", "generated"}

    created = api_client.post(
        "/api/v1/admin/users",
        json={"username": f"col-{uuid.uuid4().hex[:10]}", "password": "password1"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    owned = api_client.get(
        "/api/v1/admin/collections",
        params={"user_id": created.json()["id"]},
    )
    assert owned.status_code == 200
    owned_items = owned.json()["items"]
    assert len(owned_items) >= 3
    assert all(item["user_id"] == created.json()["id"] for item in owned_items)

    calendars = api_client.get("/api/v1/admin/collections", params={"type": "calendar"})
    assert calendars.status_code == 200
    assert all(item["type"] == "calendar" for item in calendars.json()["items"])


def test_admin_collections_query_count_does_not_scale(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    for _ in range(4):
        created = api_client.post(
            "/api/v1/admin/users",
            json={"username": f"seed-{uuid.uuid4().hex[:10]}", "password": "password1"},
            headers=headers,
        )
        assert created.status_code == 201, created.text

    def list_selects() -> int:
        statements, target, listener = _listen_selects(api_client)
        try:
            response = api_client.get("/api/v1/admin/collections", params={"limit": 10})
        finally:
            event.remove(target, "before_cursor_execute", listener)
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) == 10
        return len(statements)

    small_n = list_selects()
    for _ in range(3):
        created = api_client.post(
            "/api/v1/admin/users",
            json={"username": f"n1-{uuid.uuid4().hex[:10]}", "password": "password1"},
            headers=headers,
        )
        assert created.status_code == 201, created.text
    large_n = list_selects()
    assert large_n == small_n
    assert small_n <= 6


def test_admin_collections_paginates(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    login(api_client, admin_account)
    first = api_client.get("/api/v1/admin/collections", params={"limit": 2})
    assert first.status_code == 200, first.text
    assert len(first.json()["items"]) == 2
    assert first.json()["next_cursor"]
    second = api_client.get(
        "/api/v1/admin/collections",
        params={"limit": 2, "cursor": first.json()["next_cursor"]},
    )
    assert second.status_code == 200
    first_ids = {item["id"] for item in first.json()["items"]}
    second_ids = {item["id"] for item in second.json()["items"]}
    assert first_ids.isdisjoint(second_ids)


def test_admin_collections_gate(api_client: TestClient, api_account: tuple[str, str]) -> None:
    assert api_client.get("/api/v1/admin/collections").status_code == 401
    login(api_client, api_account)
    denied = api_client.get("/api/v1/admin/collections")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"


def test_admin_collection_soft_delete_restore_round_trip(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    created = api_client.post(
        "/api/v1/calendars",
        json={"name": f"AdminDel {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    collection_id = int(created.json()["id"])
    slug = created.json()["slug"]
    event = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": collection_id,
            "summary": "Inside deleted calendar",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert event.status_code == 201, event.text
    resource_id = int(event.json()["id"])
    raw_before = event.json()["uid"]

    deleted = api_client.delete(f"/api/v1/admin/collections/{collection_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert api_client.get(f"/api/v1/calendars/{collection_id}").status_code == 404
    assert api_client.get(f"/api/v1/events/{resource_id}").status_code == 404

    gone = api_client.get("/api/v1/admin/collections")
    assert all(item["id"] != collection_id for item in gone.json()["items"])
    listed = api_client.get("/api/v1/admin/collections", params={"include_deleted": True})
    assert listed.status_code == 200
    row = next(item for item in listed.json()["items"] if item["id"] == collection_id)
    assert row["deleted_at"]
    assert row["slug"] == slug

    restored = api_client.post(
        f"/api/v1/admin/collections/{collection_id}/restore", headers=headers
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["id"] == collection_id
    assert body["deleted_at"] is None
    assert body["resource_count"] >= 1
    alive = api_client.get(f"/api/v1/calendars/{collection_id}")
    assert alive.status_code == 200
    event_again = api_client.get(f"/api/v1/events/{resource_id}")
    assert event_again.status_code == 200, event_again.text
    assert event_again.json()["uid"] == raw_before

    audit = api_client.get("/api/v1/admin/audit", params={"action": "collections.restore"})
    assert audit.status_code == 200
    assert any(item["target_id"] == collection_id for item in audit.json()["items"])


def test_admin_collection_restore_slug_conflict(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    name = f"Clash {uuid.uuid4().hex[:6]}"
    first = api_client.post("/api/v1/calendars", json={"name": name}, headers=headers)
    assert first.status_code == 201, first.text
    collection_id = int(first.json()["id"])
    slug = first.json()["slug"]
    deleted = api_client.delete(f"/api/v1/admin/collections/{collection_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    second = api_client.post("/api/v1/calendars", json={"name": name}, headers=headers)
    assert second.status_code == 201, second.text
    assert second.json()["slug"] == slug
    occupant_id = int(second.json()["id"])

    conflicted = api_client.post(
        f"/api/v1/admin/collections/{collection_id}/restore", headers=headers
    )
    assert conflicted.status_code == 409, conflicted.text
    error = conflicted.json()["error"]
    assert error["code"] == "conflict"
    assert error["detail"]["occupant_id"] == occupant_id
    still = api_client.get(
        "/api/v1/admin/collections", params={"include_deleted": True, "limit": 50}
    )
    row = next(item for item in still.json()["items"] if item["id"] == collection_id)
    assert row["deleted_at"]


def test_admin_collection_mutate_gate(api_client: TestClient, api_account: tuple[str, str]) -> None:
    login(api_client, api_account)
    calendars = api_client.get("/api/v1/calendars").json()["items"]
    collection_id = int(next(item["id"] for item in calendars if item["slug"] == "calendar"))
    denied = api_client.delete(f"/api/v1/admin/collections/{collection_id}")
    assert denied.status_code == 403
    restore = api_client.post(f"/api/v1/admin/collections/{collection_id}/restore")
    assert restore.status_code == 403
