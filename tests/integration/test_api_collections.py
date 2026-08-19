"""REST 日历 / 通讯录集合。"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.highlights.service import HighlightsService
from tests.integration.conftest import login

pytestmark = pytest.mark.integration


@contextmanager
def capture_sql(app: FastAPI) -> Iterator[list[str]]:
    statements: list[str] = []
    engine = app.state.engine.sync_engine

    def before_cursor_execute(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del conn, cursor, parameters, context, executemany
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


def _calendar_id(client: TestClient) -> int:
    items = client.get("/api/v1/calendars").json()["items"]
    return int(next(item["id"] for item in items if item["slug"] == "calendar"))


def _assert_collection_urls(item: dict[str, object], username: str, home: str) -> None:
    slug = str(item["slug"])
    dav = str(item["dav_url"])
    compat = str(item["compat_url"])
    assert dav.startswith("http")
    assert compat.startswith("http")
    assert dav.endswith(f"/dav/{home}/{username}/{slug}/")
    assert compat.endswith(f"/compat/{home}/{username}/{slug}/")
    assert isinstance(item["resource_count"], int)
    assert int(item["resource_count"]) >= 0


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


def test_addressbooks_and_highlights(api_client: TestClient, api_account: tuple[str, str]) -> None:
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
    assert "next_cursor" in highlights.json()


def test_calendars_require_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/calendars").status_code == 401
    assert api_client.post("/api/v1/calendars", json={"name": "X"}).status_code == 401


def test_collection_dav_urls_and_resource_counts(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, _password = api_account
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Counted Event",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text

    listed = api_client.get("/api/v1/calendars")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert items
    for item in items:
        _assert_collection_urls(item, username, "calendars")
    main = next(item for item in items if item["slug"] == "calendar")
    assert main["resource_count"] >= 1

    books = api_client.get("/api/v1/addressbooks")
    assert books.status_code == 200, books.text
    for item in books.json()["items"]:
        _assert_collection_urls(item, username, "addressbooks")

    detail = api_client.get(f"/api/v1/calendars/{calendar_id}")
    assert detail.status_code == 200, detail.text
    shown = detail.json()
    _assert_collection_urls(shown, username, "calendars")
    assert shown["resource_count"] == main["resource_count"]


def test_calendar_list_resource_counts_are_not_n_plus_one(
    api_client: TestClient, api_account: tuple[str, str], api_app: FastAPI
) -> None:
    headers = login(api_client, api_account)
    for index in range(3):
        created = api_client.post(
            "/api/v1/calendars",
            json={"name": f"Extra {index}"},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        event = api_client.post(
            "/api/v1/events",
            json={
                "calendar_id": created.json()["id"],
                "summary": f"Event {index}",
                "dtstart": "2026-09-07T09:00:00+08:00",
                "dtend": "2026-09-07T10:00:00+08:00",
                "time_type": "zoned",
                "tzid": "Asia/Shanghai",
            },
            headers=headers,
        )
        assert event.status_code == 201, event.text

    with capture_sql(api_app) as statements:
        listed = api_client.get("/api/v1/calendars")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) >= 5
    resource_sql = [sql for sql in statements if "dav_resources" in sql.lower()]
    assert len(resource_sql) == 1, resource_sql
    assert "count(" in resource_sql[0].lower()


def test_trash_entries_include_titles(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": _calendar_id(api_client),
            "summary": "Trash Title",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    deleted = api_client.delete(f"/api/v1/events/{resource_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    trashed = api_client.get("/api/v1/trash", params={"type": "event"})
    assert trashed.status_code == 200, trashed.text
    match = next(item for item in trashed.json()["items"] if item["id"] == resource_id)
    assert match["type"] == "event"
    assert match["title"] == "Trash Title"


def test_highlights_cursor_pagination(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    books = api_client.get("/api/v1/addressbooks").json()["items"]
    book_id = int(next(item["id"] for item in books if item["slug"] == "contacts"))
    created = api_client.post(
        "/api/v1/contacts",
        json={
            "addressbook_id": book_id,
            "fn": "Alice",
            "dates": [{"kind": "birthday", "year": 2010, "month": 8, "day": 17}],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text

    async def _reconcile() -> None:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                await HighlightsService(RuntimeSettings.defaults()).reconcile_user(session, user_id)
        finally:
            await engine.dispose()

    asyncio.run(_reconcile())
    params: dict[str, str | int] = {
        "start": "2025-01-01T00:00:00+08:00",
        "end": "2032-01-01T00:00:00+08:00",
        "limit": 2,
    }
    first = api_client.get("/api/v1/highlights", params=params)
    assert first.status_code == 200, first.text
    body = first.json()
    assert len(body["items"]) == 2
    cursor = body["next_cursor"]
    assert cursor
    second = api_client.get("/api/v1/highlights", params={**params, "cursor": str(cursor)})
    assert second.status_code == 200, second.text
    page_two = second.json()
    assert page_two["items"]
    first_ids = {(item["resource_id"], item["recurrence_id"]) for item in body["items"]}
    second_ids = {(item["resource_id"], item["recurrence_id"]) for item in page_two["items"]}
    assert first_ids.isdisjoint(second_ids)
    bad = api_client.get("/api/v1/highlights", params={**params, "cursor": "%%%"})
    assert bad.status_code == 400
