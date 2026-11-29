"""Widget 聚合 REST：鉴权、只读、逾期待办、Highlights summary。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.highlights.service import HighlightsService
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.service import WidgetTokenService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login
from tests.integration.test_api_events import _seed_external_event

pytestmark = pytest.mark.integration


def _calendar_id(client: TestClient, *, writable: bool = True) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(
            item["id"]
            for item in calendars
            if item["slug"] == "calendar" and item["writable"] is writable
        )
    )


def test_widget_today_requires_auth(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/widget/today")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_widget_today_query_token_ignored(api_client: TestClient, widget_token: str) -> None:
    response = api_client.get("/api/v1/widget/today", params={"token": widget_token})
    assert response.status_code == 401


def test_widget_session_forbids_extra_fields(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/widget/session", json={"token": "wdg_1_x", "extra": True})
    assert response.status_code == 422


async def test_widget_cidr_deny(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await WidgetTokenService().issue(
                session, username=username, label="lan", allowed_cidrs="127.0.0.1/32"
            )
            token = issued.token
    finally:
        await engine.dispose()
    response = api_client.get("/api/v1/widget/today", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_widget_today_mcp_bearer_is_401(api_client: TestClient, mcp_token: str) -> None:
    response = api_client.get(
        "/api/v1/widget/today", headers={"Authorization": f"Bearer {mcp_token}"}
    )
    assert response.status_code == 401


def test_widget_today_session_is_writable(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    login(api_client, api_account)
    response = api_client.get("/api/v1/widget/today")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["writable"] is True
    assert body["tzid"] == TEST_USER_TZID
    assert body["date"]
    assert "events" in body and "tasks" in body and "dates" in body


def test_widget_today_bearer_is_readonly(api_client: TestClient, widget_token: str) -> None:
    response = api_client.get(
        "/api/v1/widget/today", headers={"Authorization": f"Bearer {widget_token}"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["writable"] is False


def test_widget_session_cookie_is_readonly(api_client: TestClient, widget_token: str) -> None:
    boot = api_client.post("/api/v1/widget/session", json={"token": widget_token})
    assert boot.status_code == 204, boot.text
    cookie = boot.headers.get("set-cookie", "")
    assert "meridian_widget=" in cookie.lower()
    assert "httponly" in cookie.lower()
    cookie_age = int(
        next(
            value.split("=", 1)[1]
            for value in cookie.split("; ")
            if value.lower().startswith("max-age=")
        )
    )
    assert 0 < cookie_age <= 90 * 24 * 60 * 60
    assert "path=/" in cookie.lower()
    assert "path=/widget" not in cookie.lower()
    today = api_client.get("/api/v1/widget/today")
    assert today.status_code == 200, today.text
    assert today.json()["writable"] is False


async def test_widget_session_cookie_does_not_outlive_token(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await WidgetTokenService().issue(
                session,
                username=username,
                label="short-lived",
                expires_at=datetime.now().astimezone() + timedelta(seconds=90),
            )
            token = issued.token
    finally:
        await engine.dispose()
    boot = api_client.post("/api/v1/widget/session", json={"token": token})
    assert boot.status_code == 204, boot.text
    cookie = boot.headers["set-cookie"]
    cookie_age = int(
        next(
            value.split("=", 1)[1]
            for value in cookie.split("; ")
            if value.lower().startswith("max-age=")
        )
    )
    assert 0 < cookie_age <= 90


def test_widget_referrer_policy(api_client: TestClient) -> None:
    widget = api_client.get("/widget/")
    assert widget.headers.get("referrer-policy") == "no-referrer"
    api = api_client.get("/api/v1/widget/today")
    assert api.headers.get("referrer-policy") == "no-referrer"


def test_widget_today_includes_overdue_task_and_excludes_generated(
    api_client: TestClient,
    api_account: tuple[str, str],
    frozen_clock: FrozenClock,
) -> None:
    previous = set_clock(frozen_clock)
    try:
        headers = login(api_client, api_account)
        calendar_id = _calendar_id(api_client)
        later = datetime(2026, 8, 17, 13, 30, tzinfo=ZoneInfo(TEST_USER_TZID))
        created_event = api_client.post(
            "/api/v1/events",
            json={
                "calendar_id": calendar_id,
                "summary": "Widget standup",
                "dtstart": later.isoformat(),
                "dtend": (later + timedelta(hours=1)).isoformat(),
                "time_type": "zoned",
                "tzid": TEST_USER_TZID,
            },
            headers=headers,
        )
        assert created_event.status_code == 201, created_event.text

        created_task = api_client.post(
            "/api/v1/tasks",
            json={
                "calendar_id": calendar_id,
                "summary": "Widget overdue drill",
                "due": "2026-08-16",
                "time_type": "date",
                "status": "NEEDS-ACTION",
            },
            headers=headers,
        )
        assert created_task.status_code == 201, created_task.text
        task_id = created_task.json()["id"]

        today = api_client.get("/api/v1/widget/today")
        assert today.status_code == 200, today.text
        body = today.json()
        assert body["date"] == "2026-08-17"
        assert any(item["summary"] == "Widget standup" for item in body["events"]), body["events"]
        assert any(item["summary"] == "Widget overdue drill" for item in body["tasks"]), body[
            "tasks"
        ]
        assert body["tasks"][0]["summary"] == "Widget overdue drill"
        assert body["next_event_id"] == created_event.json()["id"]

        done = api_client.post(f"/api/v1/tasks/{task_id}/complete", headers=headers)
        assert done.status_code == 200, done.text
    finally:
        set_clock(previous)
        reset_clock()


def test_widget_bearer_cannot_complete_task(
    api_client: TestClient,
    api_account: tuple[str, str],
    widget_token: str,
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/tasks",
        json={
            "calendar_id": calendar_id,
            "summary": "Widget secret complete",
            "due": datetime.now(tz=ZoneInfo(TEST_USER_TZID)).date().isoformat(),
            "time_type": "date",
            "status": "NEEDS-ACTION",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    api_client.cookies.clear()
    denied = api_client.post(
        f"/api/v1/tasks/{task_id}/complete",
        headers={"Authorization": f"Bearer {widget_token}"},
    )
    assert denied.status_code in (401, 403)

    headers = login(api_client, api_account)
    done = api_client.post(f"/api/v1/tasks/{task_id}/complete", headers=headers)
    assert done.status_code == 200, done.text


async def test_widget_dates_include_highlight_summary(
    api_client: TestClient,
    api_account: tuple[str, str],
    widget_token: str,
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    username, _password = api_account
    previous = set_clock(frozen_clock)
    today = frozen_clock.today_in(TEST_USER_TZID)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, username)
            contacts = await session.scalar(
                select(DavCollection).where(
                    DavCollection.user_id == user.id,
                    DavCollection.slug == runtime_settings.collections.default_contacts_slug,
                    DavCollection.deleted_at.is_(None),
                )
            )
            assert contacts is not None
            uid = "widget-bday-uid"
            raw = (
                "BEGIN:VCARD\nVERSION:3.0\n"
                f"UID:{uid}\nFN:Widget Alice\nN:Alice;Widget;;;\n"
                "BDAY:2010-08-17\nEND:VCARD\n"
            ).encode()
            created = await ResourceService(runtime_settings, frozen_clock).put(
                session,
                collection_id=contacts.id,
                href=new_href(addressbook=True),
                raw_data=raw,
            )
            await HighlightsService(runtime_settings, frozen_clock).reconcile_contact(
                session, created.resource_id
            )
        listed = api_client.get(
            "/api/v1/widget/today",
            headers={"Authorization": f"Bearer {widget_token}"},
            params={"days": 7},
        )
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert body["date"] == today.isoformat()
        dates = body["dates"]
        assert any(
            item.get("summary") and "Alice" in (item.get("summary") or "") for item in dates
        ), dates
        assert any(item.get("generated_kind") for item in dates)
        assert not any(
            item.get("summary") and "Alice" in (item.get("summary") or "")
            for item in body["events"]
        )
    finally:
        await engine.dispose()
        set_clock(previous)
        reset_clock()


def _assert_no_raw_data(items: list[dict[str, Any]]) -> None:
    assert all("raw_data" not in item for item in items)


def _assert_widget_overlay(body: dict[str, Any]) -> None:
    _assert_no_raw_data(body["events"])
    _assert_no_raw_data(body["tasks"])
    added = next(item for item in body["events"] if item["overlay"] == "add")
    assert added["summary"] == "Widget overlay extra"
    assert added["overlay_hidden"] is False
    patched = next(item for item in body["events"] if item["overlay"] == "patch")
    assert patched["summary"] == "Patched school"
    assert patched["overlay_hidden"] is False
    hidden = next(item for item in body["tasks"] if item["overlay"] == "hide")
    assert hidden["summary"] == "Overlay homework"
    assert hidden["overlay_hidden"] is True


def test_widget_today_overlays_add_and_hide_for_session_and_token(
    api_client: TestClient,
    api_account: tuple[str, str],
    widget_token: str,
    integration_settings: Settings,
) -> None:
    clock = FrozenClock(datetime(2026, 9, 7, 10, 45, tzinfo=ZoneInfo(TEST_USER_TZID)))
    previous = set_clock(clock)
    try:
        headers = login(api_client, api_account)
        user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
        ext_id, event_id, todo_id = _seed_external_event(integration_settings, user_id)

        patched = api_client.patch(
            f"/api/v1/events/{event_id}",
            json={"summary": "Patched school"},
            headers=headers,
        )
        assert patched.status_code == 200, patched.text

        deleted = api_client.delete(f"/api/v1/tasks/{todo_id}", headers=headers)
        assert deleted.status_code in (200, 204), deleted.text

        created = api_client.post(
            "/api/v1/events",
            json={
                "calendar_id": ext_id,
                "summary": "Widget overlay extra",
                "dtstart": "2026-09-07T11:00:00+08:00",
                "dtend": "2026-09-07T12:00:00+08:00",
                "time_type": "zoned",
                "tzid": TEST_USER_TZID,
            },
            headers=headers,
        )
        assert created.status_code == 201, created.text
        assert str(created.json()["id"]).startswith("uid:")

        session_today = api_client.get("/api/v1/widget/today")
        assert session_today.status_code == 200, session_today.text
        session_body = session_today.json()
        assert session_body["writable"] is True
        _assert_widget_overlay(session_body)

        api_client.cookies.clear()
        token_today = api_client.get(
            "/api/v1/widget/today",
            headers={"Authorization": f"Bearer {widget_token}"},
        )
        assert token_today.status_code == 200, token_today.text
        token_body = token_today.json()
        assert token_body["writable"] is False
        _assert_widget_overlay(token_body)

        boot = api_client.post("/api/v1/widget/session", json={"token": widget_token})
        assert boot.status_code == 204, boot.text
        cookie_today = api_client.get("/api/v1/widget/today")
        assert cookie_today.status_code == 200, cookie_today.text
        cookie_body = cookie_today.json()
        assert cookie_body["writable"] is False
        _assert_widget_overlay(cookie_body)
    finally:
        set_clock(previous)
        reset_clock()
