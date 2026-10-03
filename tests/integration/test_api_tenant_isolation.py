"""双用户 REST 隔离冒烟：日历 / 事件 / 待办 / 联系人 / 工时互不可见。"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import csrf_headers, login

pytestmark = pytest.mark.integration

_WINDOW = {
    "start": "2026-09-07T00:00:00+08:00",
    "end": "2026-09-08T00:00:00+08:00",
}


def _logout(client: TestClient) -> None:
    token = client.cookies.get("meridian_csrf")
    if token:
        client.post("/api/v1/auth/logout", headers=csrf_headers(client))


def _writable_calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def _contacts_id(client: TestClient) -> int:
    listed = client.get("/api/v1/addressbooks")
    assert listed.status_code == 200, listed.text
    return int(next(item["id"] for item in listed.json()["items"] if item["slug"] == "contacts"))


def test_second_user_cannot_see_or_mutate_first_user_data(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    headers_a = login(api_client, api_account)
    calendar_id = _writable_calendar_id(api_client)
    book_id = _contacts_id(api_client)

    extra = api_client.post(
        "/api/v1/calendars",
        json={"name": "Secret", "color": "#112233"},
        headers=headers_a,
    )
    assert extra.status_code == 201, extra.text
    extra_id = extra.json()["id"]

    event = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Private event",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers_a,
    )
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]

    due = datetime.now(tz=ZoneInfo("Asia/Shanghai")).date().isoformat()
    task = api_client.post(
        "/api/v1/tasks",
        json={
            "calendar_id": calendar_id,
            "summary": "Private task",
            "due": due,
            "time_type": "date",
            "status": "NEEDS-ACTION",
        },
        headers=headers_a,
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    contact = api_client.post(
        "/api/v1/contacts",
        json={"addressbook_id": book_id, "fn": "Secret Person"},
        headers=headers_a,
    )
    assert contact.status_code == 201, contact.text
    contact_id = contact.json()["id"]

    started = datetime.now(tz=ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
    ended = started + timedelta(hours=1)
    record = api_client.post(
        "/api/v1/time-records",
        headers=headers_a,
        json={
            "description": "Private hours",
            "started_at": started.isoformat(),
            "ended_at": ended.isoformat(),
        },
    )
    assert record.status_code == 201, record.text
    record_id = record.json()["id"]
    record_window = {
        "start": (started - timedelta(hours=1)).isoformat(),
        "end": (ended + timedelta(hours=1)).isoformat(),
    }

    _logout(api_client)
    headers_b = login(api_client, other_api_account)

    calendar_names = {item["name"] for item in api_client.get("/api/v1/calendars").json()["items"]}
    assert "Secret" not in calendar_names

    hidden_calendar = api_client.get(f"/api/v1/calendars/{extra_id}")
    assert hidden_calendar.status_code == 404
    assert hidden_calendar.json()["error"]["code"] == "not_found"

    events = api_client.get("/api/v1/events", params=_WINDOW)
    assert events.status_code == 200
    assert all(item["id"] != event_id for item in events.json()["items"])
    hidden_event = api_client.get(f"/api/v1/events/{event_id}")
    assert hidden_event.status_code == 404
    assert hidden_event.json()["error"]["code"] == "not_found"

    hidden_task = api_client.get(f"/api/v1/tasks/{task_id}")
    assert hidden_task.status_code == 404
    assert hidden_task.json()["error"]["code"] == "not_found"

    contacts = api_client.get("/api/v1/contacts")
    assert contacts.status_code == 200
    assert "Secret Person" not in {item["display_name"] for item in contacts.json()["items"]}
    hidden_contact = api_client.get(f"/api/v1/contacts/{contact_id}")
    assert hidden_contact.status_code == 404
    assert hidden_contact.json()["error"]["code"] == "not_found"

    records = api_client.get("/api/v1/time-records", params=record_window)
    assert records.status_code == 200
    assert all(item["id"] != record_id for item in records.json()["items"])
    hidden_record = api_client.get(f"/api/v1/time-records/{record_id}")
    assert hidden_record.status_code == 404
    assert hidden_record.json()["error"]["code"] == "not_found"

    hijack_event = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Hijack",
            "dtstart": "2026-09-07T11:00:00+08:00",
            "dtend": "2026-09-07T12:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers_b,
    )
    assert hijack_event.status_code == 404

    hijack_patch = api_client.patch(
        f"/api/v1/calendars/{extra_id}",
        json={"name": "Stolen"},
        headers=headers_b,
    )
    assert hijack_patch.status_code == 404
