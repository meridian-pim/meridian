"""REST 待办：创建、完成、completed 视图。"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import FrozenClock, set_clock
from meridian.core.config import Settings
from tests.integration import test_api_events
from tests.integration.conftest import login
from tests.integration.test_api_events import _WINDOW, _resource_etag_raw, _seed_external_event

pytestmark = pytest.mark.integration

_PRIO_WINDOW = {
    "view": "all",
    "start": "2026-06-01T00:00:00+08:00",
    "end": "2026-06-20T00:00:00+08:00",
}


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def test_tasks_require_auth(api_client: TestClient) -> None:
    listed = api_client.get("/api/v1/tasks")
    assert listed.status_code == 401


def test_create_complete_and_list_completed(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    due = datetime.now(tz=ZoneInfo("Asia/Shanghai")).date().isoformat()
    created = api_client.post(
        "/api/v1/tasks",
        json={
            "calendar_id": calendar_id,
            "summary": "Write homework",
            "due": due,
            "time_type": "date",
            "status": "NEEDS-ACTION",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    resource_id = body["id"]
    uid = body["uid"]
    assert uid
    assert body["collection_id"] == calendar_id

    detail = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["summary"] == "Write homework"

    by_uid = api_client.get(f"/api/v1/tasks/uid:{uid}")
    assert by_uid.status_code == 200, by_uid.text
    assert by_uid.json()["id"] == resource_id

    done = api_client.post(f"/api/v1/tasks/{resource_id}/complete", headers=headers)
    assert done.status_code == 200, done.text
    completed = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert completed.status_code == 200
    parsed = completed.json()
    assert parsed["status"] == "COMPLETED"
    assert parsed["percent_complete"] == 100
    assert parsed["completed"]

    # 日历总览需要已完成格，保留普通待办列表的默认约定。
    default = api_client.get("/api/v1/tasks", params={"view": "all"})
    assert resource_id not in {item["id"] for item in default.json()["items"]}
    projection = api_client.get(
        "/api/v1/tasks", params={"view": "all", "include_completed": True, "include_undated": False}
    )
    assert resource_id in {item["id"] for item in projection.json()["items"]}

    listed = api_client.get("/api/v1/tasks", params={"view": "completed"})
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(item["id"] == resource_id for item in items)

    deleted = api_client.delete(f"/api/v1/tasks/{resource_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert missing.status_code == 404


def test_task_reminder_and_occurrence_fields(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/tasks",
        json={
            "calendar_id": calendar_id,
            "summary": "Alarm todo",
            "due": "2026-09-07",
            "time_type": "date",
            "priority": 5,
            "percent_complete": 0,
            "reminder_minutes": 30,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    detail = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["alarm_complexity"] == "simple"
    assert body["reminder_minutes"] == 30
    assert body["priority"] == 5
    assert "BEGIN:VALARM" in body["raw_data"]

    listed = api_client.get(
        "/api/v1/tasks",
        params={
            "view": "all",
            "start": "2026-09-07T00:00:00+08:00",
            "end": "2026-09-08T00:00:00+08:00",
        },
    )
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["items"] if item["id"] == resource_id)
    assert match["has_alarms"] is True
    assert match["priority"] == 5
    assert match["percent_complete"] == 0
    assert match["due"]
    assert match["is_all_day"] is True
    assert match["collection_name"]

    dest = api_client.post("/api/v1/calendars", json={"name": "Task dest"}, headers=headers)
    assert dest.status_code == 201, dest.text
    dest_id = dest.json()["id"]
    moved = api_client.patch(
        f"/api/v1/tasks/{resource_id}",
        json={"calendar_id": dest_id},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["collection_id"] == dest_id
    assert moved.json()["id"] == resource_id
    after = api_client.get(f"/api/v1/tasks/{resource_id}").json()
    assert after["collection_id"] == dest_id
    assert after["uid"] == created.json()["uid"]
    assert after["reminder_minutes"] == 30


def _create_task(
    client: TestClient,
    headers: dict[str, str],
    calendar_id: int,
    *,
    summary: str,
    due: str | None = None,
    priority: int | None = None,
    status: str | None = None,
    categories: list[str] | None = None,
) -> int:
    body: dict[str, Any] = {
        "calendar_id": calendar_id,
        "summary": summary,
    }
    if due is not None:
        body["due"] = due
        body["time_type"] = "date"
    if priority is not None:
        body["priority"] = priority
    if status is not None:
        body["status"] = status
    if categories is not None:
        body["categories"] = categories
    created = client.post("/api/v1/tasks", json=body, headers=headers)
    assert created.status_code == 201, created.text
    return int(created.json()["id"])


def _list_tasks(client: TestClient, extra: list[tuple[str, str]]) -> Any:
    params: list[tuple[str, str | int | float | bool | None]] = [
        ("view", str(_PRIO_WINDOW["view"])),
        ("start", str(_PRIO_WINDOW["start"])),
        ("end", str(_PRIO_WINDOW["end"])),
        *extra,
    ]
    listed = client.get("/api/v1/tasks", params=params)
    assert listed.status_code == 200, listed.text
    return listed.json()


def test_list_tasks_filters_priority_bands(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    due = "2026-06-10"
    unset_id = _create_task(api_client, headers, calendar_id, summary="unset", due=due)
    zero_id = _create_task(api_client, headers, calendar_id, summary="zero", due=due, priority=0)
    high_lo = _create_task(api_client, headers, calendar_id, summary="high-1", due=due, priority=1)
    high_hi = _create_task(api_client, headers, calendar_id, summary="high-4", due=due, priority=4)
    medium_id = _create_task(
        api_client, headers, calendar_id, summary="medium", due=due, priority=5
    )
    low_lo = _create_task(api_client, headers, calendar_id, summary="low-6", due=due, priority=6)
    low_hi = _create_task(api_client, headers, calendar_id, summary="low-9", due=due, priority=9)

    def ids(band: str) -> set[int]:
        items = _list_tasks(api_client, [("priority", band)])["items"]
        return {int(item["id"]) for item in items}

    assert ids("none") == {unset_id, zero_id}
    assert ids("high") == {high_lo, high_hi}
    assert ids("medium") == {medium_id}
    assert ids("low") == {low_lo, low_hi}
    combined = _list_tasks(api_client, [("priority", "high"), ("priority", "none")])
    assert {int(item["id"]) for item in combined["items"]} == {
        unset_id,
        zero_id,
        high_lo,
        high_hi,
    }


def test_list_tasks_priority_applied_before_cursor_slice(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    """先切片再过滤会把第一页滤空：8 条 low 排在 8 条 high 前面，limit=5。"""
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    low_ids = [
        _create_task(
            api_client,
            headers,
            calendar_id,
            summary=f"low-{index}",
            due=f"2026-06-{index:02d}",
            priority=9,
        )
        for index in range(1, 9)
    ]
    high_ids = [
        _create_task(
            api_client,
            headers,
            calendar_id,
            summary=f"high-{index}",
            due=f"2026-06-{index:02d}",
            priority=1,
        )
        for index in range(9, 17)
    ]
    first = _list_tasks(api_client, [("priority", "high"), ("limit", "5")])
    first_ids = [int(item["id"]) for item in first["items"]]
    assert len(first_ids) == 5
    assert set(first_ids).issubset(set(high_ids))
    assert not set(first_ids) & set(low_ids)
    assert first["next_cursor"]
    second = _list_tasks(
        api_client,
        [("priority", "high"), ("limit", "5"), ("cursor", str(first["next_cursor"]))],
    )
    second_ids = [int(item["id"]) for item in second["items"]]
    assert len(second_ids) == 3
    assert set(first_ids + second_ids) == set(high_ids)
    assert second["next_cursor"] is None


def test_list_tasks_priority_combines_with_tags_status_window(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    match_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="keep",
        due="2026-06-10",
        priority=1,
        status="NEEDS-ACTION",
        categories=["work"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="wrong-tag",
        due="2026-06-10",
        priority=1,
        status="NEEDS-ACTION",
        categories=["home"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="wrong-priority",
        due="2026-06-10",
        priority=5,
        status="NEEDS-ACTION",
        categories=["work"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="wrong-status",
        due="2026-06-10",
        priority=1,
        status="COMPLETED",
        categories=["work"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="outside-window",
        due="2026-07-01",
        priority=1,
        status="NEEDS-ACTION",
        categories=["work"],
    )
    listed = _list_tasks(
        api_client,
        [
            ("priority", "high"),
            ("tags_any", "work"),
            ("status", "NEEDS-ACTION"),
        ],
    )
    assert [int(item["id"]) for item in listed["items"]] == [match_id]


def test_list_tasks_rejects_invalid_priority(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    login(api_client, api_account)
    response = api_client.get(
        "/api/v1/tasks",
        params=[
            ("view", "all"),
            ("start", str(_PRIO_WINDOW["start"])),
            ("end", str(_PRIO_WINDOW["end"])),
            ("priority", "urgent"),
        ],
    )
    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "validation_error"
    fields = payload["error"]["detail"]["fields"]
    assert any(key == "priority" or key.startswith("priority.") for key in fields)


def _ids(payload: Any) -> list[int]:
    return [int(item["id"]) for item in payload["items"]]


def test_undated_task_detail_and_views(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    open_id = _create_task(api_client, headers, calendar_id, summary="Inbox later")
    done_id = _create_task(
        api_client, headers, calendar_id, summary="Inbox done", status="COMPLETED"
    )
    today_due = datetime.now(tz=ZoneInfo("Asia/Shanghai")).date().isoformat()
    dated_id = _create_task(api_client, headers, calendar_id, summary="Due today", due=today_due)

    detail = api_client.get(f"/api/v1/tasks/{open_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["undated"] is True
    assert body["due"] is None
    assert body["dtstart"] is None

    all_items = api_client.get("/api/v1/tasks", params={"view": "all"}).json()["items"]
    all_ids = {int(item["id"]) for item in all_items}
    assert {open_id, dated_id} <= all_ids
    assert done_id not in all_ids
    inbox = next(item for item in all_items if int(item["id"]) == open_id)
    assert inbox["undated"] is True
    assert inbox["instance_start"] is None
    assert inbox["instance_end"] is None
    assert inbox["due"] is None

    next_day = (date.fromisoformat(today_due) + timedelta(days=1)).isoformat()
    date_window = {
        "view": "all",
        "start": f"{today_due}T00:00:00+08:00",
        "end": f"{next_day}T00:00:00+08:00",
    }
    windowed = api_client.get(
        "/api/v1/tasks",
        params={**date_window, "include_undated": False},
    )
    assert windowed.status_code == 200, windowed.text
    windowed_ids = {int(item["id"]) for item in windowed.json()["items"]}
    assert dated_id in windowed_ids
    assert open_id not in windowed_ids

    legacy_windowed = api_client.get("/api/v1/tasks", params=date_window)
    assert legacy_windowed.status_code == 200, legacy_windowed.text
    legacy_windowed_ids = {int(item["id"]) for item in legacy_windowed.json()["items"]}
    assert open_id in legacy_windowed_ids

    completed_ids = {
        int(item["id"])
        for item in api_client.get("/api/v1/tasks", params={"view": "completed"}).json()["items"]
    }
    assert done_id in completed_ids
    assert open_id not in completed_ids

    today_ids = {
        int(item["id"])
        for item in api_client.get("/api/v1/tasks", params={"view": "today"}).json()["items"]
    }
    assert open_id in today_ids
    assert done_id not in today_ids
    assert dated_id in today_ids

    upcoming_ids = {
        int(item["id"])
        for item in api_client.get("/api/v1/tasks", params={"view": "upcoming"}).json()["items"]
    }
    assert open_id in upcoming_ids
    assert done_id not in upcoming_ids


def test_undated_task_pagination_mixed_with_dated(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    dated_ids = [
        _create_task(
            api_client,
            headers,
            calendar_id,
            summary=f"dated-{index}",
            due=f"2026-06-{10 + index:02d}",
        )
        for index in range(2)
    ]
    undated_ids = [
        _create_task(api_client, headers, calendar_id, summary=f"inbox-{index}")
        for index in range(3)
    ]
    expected = dated_ids + sorted(undated_ids)
    seen: list[int] = []
    cursor: str | None = None
    pages = 0
    while True:
        extra: list[tuple[str, str]] = [("limit", "2")]
        if cursor is not None:
            extra.append(("cursor", cursor))
        payload = _list_tasks(api_client, extra)
        page_ids = _ids(payload)
        assert len(page_ids) <= 2
        seen.extend(page_ids)
        pages += 1
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert pages < 10
    assert seen == expected
    assert len(seen) == len(set(seen))
    assert pages == 3
    first = _list_tasks(api_client, [("limit", "2")])
    assert _ids(first) == dated_ids
    assert first["next_cursor"]
    second = _list_tasks(api_client, [("limit", "2"), ("cursor", str(first["next_cursor"]))])
    assert _ids(second) == sorted(undated_ids)[:2]
    garbage = api_client.get(
        "/api/v1/tasks",
        params={
            "view": "all",
            "start": str(_PRIO_WINDOW["start"]),
            "end": str(_PRIO_WINDOW["end"]),
            "cursor": "%%%",
        },
    )
    assert garbage.status_code == 400
    assert garbage.json()["error"]["code"] == "invalid_payload"


def test_undated_task_filters_tags_priority_and_q(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    match_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="needle inbox",
        priority=1,
        categories=["work"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="needle inbox",
        priority=1,
        categories=["home"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="needle inbox",
        priority=5,
        categories=["work"],
    )
    _create_task(
        api_client,
        headers,
        calendar_id,
        summary="other inbox",
        priority=1,
        categories=["work"],
    )
    listed = _list_tasks(
        api_client,
        [
            ("priority", "high"),
            ("tags_any", "work"),
            ("q", "needle"),
        ],
    )
    assert _ids(listed) == [match_id]
    excluded = _list_tasks(
        api_client,
        [
            ("tags_not", "home"),
            ("q", "needle"),
            ("priority", "high"),
        ],
    )
    assert match_id in _ids(excluded)
    assert all(int(item["id"]) != match_id or item["undated"] is True for item in excluded["items"])


def _local_today() -> date:
    return datetime.now(tz=ZoneInfo("Asia/Shanghai")).date()


def test_list_tasks_today_excludes_old_completed_from_first_page(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    today = _local_today()
    old_due = (today - timedelta(days=40)).isoformat()
    completed_ids = [
        _create_task(
            api_client,
            headers,
            calendar_id,
            summary=f"old-done-{index}",
            due=old_due,
            status="COMPLETED",
        )
        for index in range(8)
    ]
    overdue_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="overdue-open",
        due=(today - timedelta(days=1)).isoformat(),
    )
    today_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="due-today",
        due=today.isoformat(),
    )
    listed = api_client.get("/api/v1/tasks", params={"view": "today", "limit": 5})
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    first_ids = _ids(payload)
    ours = {overdue_id, today_id, *completed_ids}
    assert overdue_id in first_ids
    assert today_id in first_ids
    assert not set(completed_ids) & set(first_ids)
    if not (set(first_ids) - ours):
        assert set(first_ids) == {overdue_id, today_id}
        assert payload["next_cursor"] is None


def test_list_tasks_today_includes_overdue_excludes_tomorrow(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    today = _local_today()
    yesterday_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="due-yesterday",
        due=(today - timedelta(days=1)).isoformat(),
    )
    tomorrow_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="due-tomorrow",
        due=(today + timedelta(days=1)).isoformat(),
    )
    today_ids = {
        int(item["id"])
        for item in api_client.get("/api/v1/tasks", params={"view": "today"}).json()["items"]
    }
    assert yesterday_id in today_ids
    assert tomorrow_id not in today_ids


def test_list_tasks_all_default_window_includes_far_future(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    far_id = _create_task(
        api_client,
        headers,
        calendar_id,
        summary="due-next-year",
        due=(_local_today() + timedelta(days=400)).isoformat(),
    )
    listed = api_client.get("/api/v1/tasks", params={"view": "all"})
    assert listed.status_code == 200, listed.text
    assert far_id in _ids(listed.json())


def test_readonly_complete_writes_sidecar_only(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    _ext_id, _event_id, todo_id = _seed_external_event(integration_settings, user_id)
    _etag, original_raw = asyncio.run(_resource_etag_raw(integration_settings, todo_id))
    assert "STATUS:COMPLETED" not in original_raw

    done = api_client.post(f"/api/v1/tasks/{todo_id}/complete", headers=headers)
    assert done.status_code == 200, done.text

    detail = api_client.get(f"/api/v1/tasks/{todo_id}")
    assert detail.status_code == 200, detail.text
    parsed = detail.json()
    assert parsed["status"] == "COMPLETED"
    assert parsed["percent_complete"] == 100
    assert "STATUS:COMPLETED" not in parsed["raw_data"]
    assert parsed["raw_data"] == original_raw
    stored_etag, stored_raw = asyncio.run(_resource_etag_raw(integration_settings, todo_id))
    assert stored_raw == original_raw
    assert "STATUS:COMPLETED" not in stored_raw
    assert stored_etag == _etag

    listed = api_client.get(
        "/api/v1/tasks",
        params={
            "view": "all",
            "status": "COMPLETED",
            "start": _WINDOW["start"],
            "end": _WINDOW["end"],
        },
    )
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["items"] if item["id"] == todo_id)
    assert match["overlay"] == "patch"
    assert match["status"] == "COMPLETED"


def test_task_deadlines_match_local_instances_and_overrides(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """列表、详情原值和看板对纽约换时周与单次 DUE 使用同一截止点。"""
    login(api_client, api_account)
    owner = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    raw = (
        b"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VTODO\nUID:deadline@test.invalid\n"
        b"DTSTART;TZID=America/New_York:20260228T090000\n"
        b"DUE;TZID=America/New_York:20260301T090000\n"
        b"SUMMARY:Deadline series\nRRULE:FREQ=WEEKLY;COUNT=3\nEND:VTODO\n"
        b"BEGIN:VTODO\nUID:deadline@test.invalid\n"
        b"RECURRENCE-ID;TZID=America/New_York:20260314T090000\n"
        b"DTSTART;TZID=America/New_York:20260314T090000\n"
        b"DUE;TZID=America/New_York:20260315T113000\n"
        b"END:VTODO\nEND:VCALENDAR\n"
    )
    # 模拟只读源的入库数据，读取时不回写日历。
    monkeypatch.setattr(test_api_events, "_EXT_TODO", raw)
    _, _, task_id = _seed_external_event(integration_settings, owner)
    previous = set_clock(FrozenClock(datetime(2026, 3, 16, 14, tzinfo=UTC)))
    try:
        for day, hour, minute in [(7, 13, 0), (14, 15, 30)]:
            rid = f"202603{day:02}T090000"
            expected = datetime(2026, 3, day + 1, hour, minute, tzinfo=UTC)
            params = {
                "view": "all",
                "start": "2026-03-01T00:00:00Z",
                "end": "2026-03-18T00:00:00Z",
            }
            res = api_client.get("/api/v1/tasks", params=params)
            assert res.status_code == 200, res.text
            details = api_client.get(
                f"/api/v1/tasks/{task_id}/overlay/original", params={"recurrence_id": rid}
            )
            assert details.status_code == 200, details.text
            assert datetime.fromisoformat(details.json()["due"]) == expected
            widget = api_client.get("/api/v1/widget/today")
            assert widget.status_code == 200, widget.text
            today = api_client.get("/api/v1/tasks", params={"view": "today"})
            assert today.status_code == 200, today.text
            for rows in [res.json()["items"], widget.json()["tasks"], today.json()["items"]]:
                item = next(
                    row for row in rows if row["id"] == task_id and row["recurrence_id"] == rid
                )
                assert datetime.fromisoformat(item["due"]) == expected
    finally:
        set_clock(previous)


def test_task_organization(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    """项目和父项独立、可撤销，不能借用另一账号的资源。"""
    url = "/api/v1/tasks"
    client = api_client
    assert client.get(f"{url}/organization").status_code == 401
    headers = login(client, api_account)
    calendar = _calendar_id(client)

    revisions: dict[int, str] = {}

    def create(summary: str, **links: int) -> int:
        result = client.post(
            url,
            headers=headers,
            json={
                "calendar_id": calendar,
                "summary": summary,
                "categories": ["work"],
                "organization": {
                    **links,
                    "parent_revision": revisions.get(links.get("parent_id", 0)),
                }
                if links
                else None,
            },
        )
        assert result.status_code == 201, result.text
        revisions.update(
            {row["id"]: row["resource_revision"] for row in client.get(url).json()["items"]}
        )
        return int(result.json()["id"])

    def patch(task: int, **changes: int | None) -> int:
        return client.patch(
            f"{url}/{task}/organization",
            headers=headers,
            json={
                **changes,
                "resource_revision": revisions[task],
                "parent_revision": revisions.get(changes.get("parent_id") or 0),
            },
        ).status_code

    def links_for(task: int) -> dict[str, Any]:
        links = client.get(f"{url}/organization").json()["links"]
        return next(item for item in links if item["resource_id"] == task)

    response = client.post(f"{url}/projects", headers=headers, json={"name": "  Release "})
    assert response.status_code == 201
    project = response.json()["id"]
    assert response.json()["name"] == "Release"
    assert (
        client.post(f"{url}/projects", headers=headers, json={"name": "Release"}).status_code == 409
    )
    root = create("Root")
    child = create("Child", parent_id=root, project_id=project)
    leaf = create("Leaf", parent_id=child)
    before = asyncio.run(_resource_etag_raw(integration_settings, leaf))
    assert patch(root, parent_id=root) == 409
    assert patch(root, parent_id=leaf) == 409
    assert patch(leaf, parent_id=root, project_id=project) == 204
    assert patch(leaf, parent_id=None) == 204
    assert links_for(leaf)["project_id"] == project
    assert patch(leaf, parent_id=child) == 204
    assert asyncio.run(_resource_etag_raw(integration_settings, leaf)) == before
    page = client.get(url, params={"project_id": project, "tags_all": "work"}).json()
    assert {item["id"] for item in page["items"]} == {child, leaf}
    assert patch(leaf, project_id=None) == 204
    assert links_for(leaf)["parent_id"] == child
    assert client.post(f"{url}/{root}/complete", headers=headers).status_code == 200
    assert client.get(f"{url}/{child}").json()["status"] != "COMPLETED"
    assert client.delete(f"{url}/{root}", headers=headers).status_code == 204
    assert links_for(child)["parent_id"] is None
    assert links_for(leaf)["parent_id"] == child
    assert client.post(f"/api/v1/trash/task/{root}/restore", headers=headers).status_code == 200
    assert links_for(child)["parent_id"] == root

    client.cookies.clear()
    headers = login(client, other_api_account)
    calendar = _calendar_id(client)
    other = create("Other")
    assert client.get(f"{url}/organization").json() == {"projects": [], "links": []}
    assert client.get(url, params={"project_id": project}).json()["items"] == []
    assert patch(other, parent_id=root) == 404
    assert patch(other, project_id=project) == 404
    assert patch(child, parent_id=other) == 404
    failed = client.post(
        url,
        headers=headers,
        json={
            "calendar_id": calendar,
            "summary": "Rollback",
            "organization": {"parent_id": root},
        },
    )
    assert failed.status_code == 404
    assert [item["id"] for item in client.get(url).json()["items"]] == [other]


async def test_task_link_concurrency_and_dav_reuse(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """两个独立事务互挂只允许一条边，同 href 重建不会继承旧归属。"""
    from meridian.core.errors import ConflictError
    from meridian.db.models.resource import DavResource
    from meridian.db.session import create_engine, create_session_factory, session_scope
    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.domain.resources.service import ResourceService
    from meridian.domain.tasks.organization import organize_task

    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    calendar = _calendar_id(api_client)
    url = "/api/v1/tasks"
    project = api_client.post(f"{url}/projects", json={"name": "Test"}, headers=headers).json()[
        "id"
    ]
    first, second = [
        api_client.post(
            url,
            headers=headers,
            json={
                "calendar_id": calendar,
                "summary": name,
                "organization": {"project_id": project},
            },
        ).json()["id"]
        for name in ("A", "B")
    ]
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)

    revisions = {row["id"]: row["resource_revision"] for row in api_client.get(url).json()["items"]}

    async def attach(child: int, parent: int) -> bool:
        try:
            async with session_scope(factory) as session:
                await organize_task(
                    session,
                    user_id,
                    child,
                    {"parent_id": parent},
                    revision=revisions[child],
                    parent_revision=revisions[parent],
                )
        except ConflictError:
            return False
        return True

    try:
        results = await asyncio.wait_for(
            asyncio.gather(attach(first, second), attach(second, first)), timeout=10
        )
        assert sorted(results) == [False, True]
        child, parent = (first, second) if results[0] else (second, first)
        assert api_client.delete(f"{url}/{parent}", headers=headers).status_code == 204
        async with session_scope(factory) as session:
            old = await session.get(DavResource, parent)
            assert old is not None
            result = await ResourceService(RuntimeSettings.defaults()).put(
                session,
                collection_id=calendar,
                href=old.href,
                raw_data=old.raw_data,
            )
            assert result.resource_id == parent
        assert (
            api_client.patch(
                f"{url}/{parent}/organization",
                headers=headers,
                json={"resource_revision": revisions[parent], "project_id": project},
            ).status_code
            == 412
        )
        assert (
            api_client.post(
                url,
                headers=headers,
                json={
                    "calendar_id": calendar,
                    "summary": "Stale",
                    "organization": {"parent_id": parent, "parent_revision": revisions[parent]},
                },
            ).status_code
            == 412
        )
        assert api_client.get(f"{url}/organization").json()["links"] == [
            {"resource_id": child, "project_id": project, "parent_id": None}
        ]
    finally:
        await engine.dispose()


def test_project_catalog(
    api_client: TestClient, api_account: tuple[str, str], other_api_account: tuple[str, str]
) -> None:
    """十二层移动、并发互挂、非空保护、重命名与跨账号隔离。"""
    from concurrent.futures import ThreadPoolExecutor

    c = api_client
    base = "/api/v1/tasks"
    url = base + "/projects"
    folders = base + "/folders"
    h = login(c, api_account)

    def tree() -> dict[str, Any]:
        return dict(c.get(url).json())

    def create(name: str, parent: int | None = None) -> int:
        r = c.post(
            folders,
            headers=h,
            json={"revision": tree()["revision"], "name": name, "parent_id": parent},
        )
        assert r.status_code == 204, r.text
        return int(tree()["folders"][-1]["id"])

    root = create("root")
    node = root
    for i in range(11):
        node = create(f"level{i}", node)
    p = c.post(
        url, headers=h, json={"revision": tree()["revision"], "folder_id": node, "name": "project"}
    ).json()["id"]
    rev = tree()["revision"]
    assert c.delete(f"{folders}/{node}", headers=h, params={"revision": rev}).status_code == 409
    assert c.delete(f"{folders}/{root}", headers=h, params={"revision": rev}).status_code == 409
    assert (
        c.patch(
            f"{folders}/{root}",
            headers=h,
            json={"revision": rev, "name": "root", "parent_id": node},
        ).status_code
        == 409
    )
    assert (
        c.patch(
            f"{url}/{p}", headers=h, json={"revision": rev, "name": "renamed", "parent_id": None}
        ).status_code
        == 204
    )
    assert tree()["projects"] == [{"id": p, "parent_id": None, "name": "renamed"}]
    assert c.delete(f"{folders}/{node}", headers=h, params={"revision": rev}).status_code == 412
    assert (
        c.delete(
            f"{folders}/{node}", headers=h, params={"revision": tree()["revision"]}
        ).status_code
        == 204
    )
    a, b = create("one"), create("two")
    rev = tree()["revision"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        tries = [
            pool.submit(
                c.patch,
                f"{folders}/{x}",
                headers=h,
                json={"name": str(x), "revision": rev, "parent_id": y},
            )
            for x, y in [(a, b), (b, a)]
        ]
        assert sorted(f.result(timeout=12).status_code for f in tries) == [204, 412]
    h = login(c, other_api_account)
    assert not tree()["folders"] and not tree()["projects"]
    assert (
        c.post(
            url, headers=h, json={"name": "no", "revision": tree()["revision"], "folder_id": root}
        ).status_code
        == 404
    )
    assert (
        c.patch(
            f"{url}/{p}",
            headers=h,
            json={"name": "no", "revision": tree()["revision"], "parent_id": None},
        ).status_code
        == 404
    )


def test_cross_calendar_projects(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    """日程、待办、工时跨日历筛选，独立清除不改原文、时间或版本。"""
    c = api_client
    h = login(c, api_account)
    cal = _calendar_id(c)
    second = c.post("/api/v1/calendars", headers=h, json={"name": "second"}).json()["id"]
    base = "/api/v1/"
    pid = c.post(base + "tasks/projects", headers=h, json={"name": "release"}).json()["id"]
    window = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-03T00:00:00Z"}
    for name, fields in [
        (
            "events",
            {"calendar_id": cal, "time_type": "date", "dtstart": "2026-03-02", "project_id": pid},
        ),
        ("tasks", {"calendar_id": second, "organization": {"project_id": pid}}),
    ]:
        url = base + name
        r = c.post(url, headers=h, json={"summary": "test", "categories": ["blue"], **fields})
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        path = f"{url}/{rid}"
        old = asyncio.run(_resource_etag_raw(integration_settings, rid))
        query = {
            **(window if name == "events" else {"view": "all"}),
            "project_id": pid,
            "tags_all": "blue",
        }
        assert [x["id"] for x in c.get(url, params=query).json()["items"]] == [rid]
        detail = c.get(path).json()
        assert detail["project_id"] == pid
        patch = {"project_id": None, "project_revision": detail["project_revision"]}
        changed = c.patch(path, headers=h, json=patch)
        assert changed.status_code == 200, changed.text
        assert c.get(url, params=query).json()["items"] == []
        assert c.patch(path, headers=h, json={**patch, "project_id": pid}).status_code == 412
        assert asyncio.run(_resource_etag_raw(integration_settings, rid)) == old
        assert c.get(path).json()["collection_id"] == fields["calendar_id"]
    url = base + "time-records"
    row = c.post(
        url,
        headers=h,
        json={
            "description": "time",
            "started_at": window["start"],
            "ended_at": "2026-03-01T01:00:00Z",
            "project_id": pid,
        },
    ).json()
    path = f"{url}/{row['id']}"
    query = {**window, "project_id": pid}
    assert [x["id"] for x in c.get(url, params=query).json()["items"]] == [row["id"]]
    assert c.get(url + "/summary", params=query).json()["total_seconds"] == 3600
    patch = {
        "project_id": None,
        "project_version": row["project_version"],
        "timer_version": row["timer_version"],
    }
    response = c.patch(path, headers=h, json=patch)
    assert response.status_code == 200, response.text
    assert response.json()["project_id"] is None
    for field in ["timer_version", "started_at", "ended_at", "description", "paused"]:
        assert row[field] == response.json()[field]
    assert c.patch(path, headers=h, json={**patch, "project_id": pid}).status_code == 409
    assert c.get(url + "/calendar", params=query).json()["items"] == []
    combined = c.patch(
        path,
        headers=h,
        json={
            **patch,
            "project_id": pid,
            "project_version": response.json()["project_version"],
            "description": "combined",
        },
    )
    assert combined.status_code == 200, combined.text
    assert combined.json()["project_id"] == pid and combined.json()["description"] == "combined"
    other = login(c, other_api_account)
    assert c.get(path).status_code == 404
    assert c.post(url, headers=other, json={"project_id": pid}).status_code == 404
    assert (
        c.post(
            base + "events",
            headers=other,
            json={
                "calendar_id": _calendar_id(c),
                "project_id": pid,
                "summary": "x",
                "time_type": "date",
                "dtstart": "2026-03-02",
            },
        ).status_code
        == 404
    )
