"""工时记录 REST：CRUD、并行 running、关联事件、范围校验。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from meridian.core.clock import FrozenClock, set_clock
from tests.integration.conftest import login


def _iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


pytestmark = pytest.mark.integration

_WINDOW = {
    "start": "2026-09-07T00:00:00+08:00",
    "end": "2026-09-08T00:00:00+08:00",
}


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def test_time_records_require_auth(api_client: TestClient) -> None:
    listed = api_client.get("/api/v1/time-records", params=_WINDOW)
    assert listed.status_code == 401


def test_create_list_patch_delete_and_parallel_running(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    first = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "write #code",
            "started_at": "2026-09-07T09:00:00+08:00",
        },
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    assert first.json()["ended_at"] is None
    assert first.json()["description"] == "write #code"

    second = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "review #docs",
            "started_at": "2026-09-07T09:30:00+08:00",
        },
    )
    assert second.status_code == 201, second.text
    running = api_client.get("/api/v1/time-records/running")
    assert running.status_code == 200, running.text
    assert {item["id"] for item in running.json()} == {first_id, second.json()["id"]}

    listed = api_client.get("/api/v1/time-records", params=_WINDOW)
    assert listed.status_code == 200, listed.text
    assert {item["id"] for item in listed.json()["items"]} == {first_id, second.json()["id"]}

    stopped = api_client.patch(
        f"/api/v1/time-records/{first_id}",
        headers=headers,
        json={"ended_at": "2026-09-07T10:00:00+08:00"},
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["ended_at"].startswith("2026-09-07T10:00:00")

    after = api_client.get("/api/v1/time-records/running")
    assert [item["id"] for item in after.json()] == [second.json()["id"]]

    deleted = api_client.delete(f"/api/v1/time-records/{first_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/time-records/{first_id}")
    assert missing.status_code == 404


def test_link_survives_event_delete(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    event = api_client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "calendar_id": calendar_id,
            "summary": "Homework #study",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
    )
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]

    record = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "Homework #study",
            "started_at": "2026-09-07T09:20:00+08:00",
            "ended_at": "2026-09-07T10:05:00+08:00",
            "linked_resource_id": event_id,
        },
    )
    assert record.status_code == 201, record.text
    body = record.json()
    assert body["linked_resource_id"] == event_id
    assert body["linked_component_type"] == "VEVENT"
    assert body["linked_summary"] == "Homework"
    assert body["planned_end_at"]

    # 已完成的关联工时可从历史重启，继承原快照和描述中的标签。
    previous = set_clock(FrozenClock(_iso("2026-09-08T10:00:00+08:00")))
    try:
        restarted = api_client.post(
            f"/api/v1/time-records/{body['id']}/actions",
            headers=headers,
            json={"action": "restart", "version": body["timer_version"]},
        )
        for key in (
            "linked_resource_id",
            "linked_component_type",
            "linked_summary",
            "description",
            "planned_end_at",
        ):
            assert (
                _iso(restarted.json()[key]) == _iso(body[key])
                if key == "planned_end_at"
                else restarted.json()[key] == body[key]
            )
        assert (
            api_client.delete(
                f"/api/v1/time-records/{restarted.json()['id']}", headers=headers
            ).status_code
            == 204
        )
    finally:
        set_clock(previous)

    linked = api_client.get("/api/v1/time-records", params={"linked_resource_id": event_id})
    assert linked.status_code == 200, linked.text
    assert [item["id"] for item in linked.json()["items"]] == [body["id"]]

    deleted = api_client.delete(f"/api/v1/events/{event_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    still = api_client.get(f"/api/v1/time-records/{body['id']}")
    assert still.status_code == 200, still.text
    assert still.json()["linked_summary"] == "Homework"
    assert still.json()["id"] == body["id"]


def test_calendar_records_follow_actual_window_and_owned_source(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    event = api_client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "calendar_id": calendar_id,
            "summary": "Earlier plan",
            "dtstart": "2026-09-06T09:00:00+08:00",
            "dtend": "2026-09-06T11:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
    )
    assert event.status_code == 201
    resource_id = event.json()["id"]

    def record(start: str, end: str, link: int | None) -> int:
        response = api_client.post(
            "/api/v1/time-records",
            headers=headers,
            json={"started_at": start, "ended_at": end, "linked_resource_id": link},
        )
        assert response.status_code == 201, response.text
        return int(response.json()["id"])

    record("2026-09-06T21:00:00+08:00", _WINDOW["start"], resource_id)
    overnight = record("2026-09-06T23:25:00+08:00", "2026-09-07T00:35:00+08:00", resource_id)
    personal = record("2026-09-07T10:00:00+08:00", "2026-09-07T11:00:00+08:00", None)
    record(_WINDOW["end"], "2026-09-08T01:00:00+08:00", None)
    path = "/api/v1/time-records/calendar"
    first = api_client.get(path, params={**_WINDOW, "limit": 1})
    assert first.status_code == 200, first.text
    body = first.json()
    assert [(item["id"], item["linked_collection_id"]) for item in body["items"]] == [
        (personal, None)
    ]
    assert body["next_cursor"]
    second = api_client.get(path, params={**_WINDOW, "cursor": body["next_cursor"]}).json()
    assert [(item["id"], item["linked_collection_id"]) for item in second["items"]] == [
        (overnight, calendar_id)
    ]
    assert second["next_cursor"] is None
    assert api_client.delete(f"/api/v1/events/{resource_id}", headers=headers).status_code == 204
    assert [item["id"] for item in api_client.get(path, params=_WINDOW).json()["items"]] == [
        personal
    ]


def test_calendar_running_record_only_overlaps_elapsed_window(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    path = "/api/v1/time-records"
    created = api_client.post(
        path, headers=headers, json={"started_at": "2026-09-06T23:00:00+08:00"}
    )
    assert created.status_code == 201, created.text
    running_id = created.json()["id"]
    future = api_client.post(
        path, headers=headers, json={"started_at": "2026-09-07T00:02:00+08:00"}
    )
    assert future.status_code == 201, future.text
    future_id = future.json()["id"]
    previous = set_clock(FrozenClock(_iso(_WINDOW["start"])))
    try:
        calendar = api_client.get(f"{path}/calendar", params=_WINDOW)
        assert calendar.status_code == 200, calendar.text
        assert calendar.json()["items"] == []
        ordinary = api_client.get(path, params=_WINDOW)
        assert ordinary.status_code == 200, ordinary.text
        assert [row["id"] for row in ordinary.json()["items"]] == [future_id, running_id]

        set_clock(FrozenClock(_iso("2026-09-07T00:01:00+08:00")))
        calendar = api_client.get(f"{path}/calendar", params=_WINDOW)
        assert calendar.status_code == 200, calendar.text
        assert [row["id"] for row in calendar.json()["items"]] == [running_id]
    finally:
        set_clock(previous)


def test_ended_before_started_rejected(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "started_at": "2026-09-07T10:00:00+08:00",
            "ended_at": "2026-09-07T09:00:00+08:00",
        },
    )
    assert created.status_code == 400
    assert created.json()["error"]["code"] == "invalid_payload"


def test_summary_groups_by_tag(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "write #code",
            "started_at": "2026-09-07T09:00:00+08:00",
            "ended_at": "2026-09-07T10:00:00+08:00",
        },
    )
    assert created.status_code == 201, created.text
    summary = api_client.get("/api/v1/time-records/summary", params=_WINDOW)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["total_seconds"] == 3600
    tags = {item["name"]: item["seconds"] for item in body["by_tag"]}
    assert tags["code"] == 3600


def test_goal_polarity_and_target_duration(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "focus #code",
            "started_at": "2026-09-07T09:00:00+08:00",
            "goal_polarity": "shorter",
            "target_duration_ms": 25 * 60 * 1000,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["goal_polarity"] == "shorter"
    assert _iso(body["target_ended_at"]) == _iso("2026-09-07T09:25:00+08:00")

    patched = api_client.patch(
        f"/api/v1/time-records/{body['id']}",
        headers=headers,
        json={"goal_polarity": "longer", "target_duration_ms": 40 * 60 * 1000},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["goal_polarity"] == "longer"
    assert _iso(patched.json()["target_ended_at"]) == _iso("2026-09-07T09:40:00+08:00")

    cleared = api_client.patch(
        f"/api/v1/time-records/{body['id']}",
        headers=headers,
        json={"target_ended_at": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["target_ended_at"] is None

    both = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "started_at": "2026-09-07T11:00:00+08:00",
            "target_ended_at": "2026-09-07T11:30:00+08:00",
            "target_duration_ms": 10 * 60 * 1000,
        },
    )
    assert both.status_code == 422


def test_patch_me_reminder_lead(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    patched = api_client.patch(
        "/api/v1/me",
        headers=headers,
        json={"time_reminder_lead_minutes": 15},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["user"]["time_reminder_lead_minutes"] == 15
    bad = api_client.patch(
        "/api/v1/me",
        headers=headers,
        json={"time_reminder_lead_minutes": 2000},
    )
    assert bad.status_code == 422


def test_segment_transitions(api_client: TestClient, api_account: tuple[str, str]) -> None:
    """暂停不计间隔，续计、切换及拆分原子执行，旧版本不能重放。"""
    headers = login(api_client, api_account)
    path = "/api/v1/time-records"

    def act(row: Mapping[str, object], action: str, **more: object) -> Response:
        return api_client.post(
            f"{path}/{row['id']}/actions",
            headers=headers,
            json={"action": action, "version": row["timer_version"], **more},
        )

    def read(row: Mapping[str, object]) -> dict[str, Any]:
        response = api_client.get(f"{path}/{row['id']}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert isinstance(body, dict)
        return body

    def now(hm: str) -> datetime:
        return _iso("2026-09-" + hm + ":00+08:00")

    previous = set_clock(FrozenClock(now("07T23:45")))
    try:
        source = api_client.post(
            path,
            headers=headers,
            json={
                "description": "校对 #work",
                "started_at": now("07T23:30").isoformat(),
                "target_duration_ms": 1800000,
            },
        ).json()
        parallel = api_client.post(path, headers=headers, json={"description": "并行"}).json()
        paused = act(source, "pause").json()
        assert paused["paused"] and _iso(paused["ended_at"]) == now("07T23:45")
        assert act(source, "pause").status_code == 409
        assert api_client.get(path + "/paused").json() == [paused]
        set_clock(FrozenClock(now("08T00:05")))
        resumed = act(paused, "resume").json()
        assert resumed["description"] == source["description"]
        assert _iso(resumed["target_ended_at"]) == now("08T00:20")
        assert act(paused, "resume").status_code == 409
        assert read(source)["ended_at"] == paused["ended_at"]
        assert act(resumed, "finish", at=now("08T00:06").isoformat()).is_error
        set_clock(FrozenClock(now("08T00:15")))
        assert act(resumed, "switch", target_id=parallel["id"], target_version=1).status_code == 409
        assert read(resumed) == resumed
        set_clock(FrozenClock(now("08T00:15")))
        switched = act(resumed, "switch", description="切换").json()
        done = read(resumed)
        assert done["ended_at"] == switched["started_at"]
        assert act(done, "split", at=done["started_at"]).is_error
        tail = act(done, "split", at=now("08T00:10").isoformat()).json()
        assert (
            _iso(read(done)["ended_at"]) == _iso(tail["started_at"])
            and tail["ended_at"] == done["ended_at"]
        )
        assert act(done, "split", at=tail["started_at"]).status_code == 409
        stale = api_client.delete(
            f"{path}/{done['id']}", headers=headers, params={"timer_version": done["timer_version"]}
        )
        assert stale.status_code == 409
        assert _iso(read(done)["ended_at"]) == _iso(tail["started_at"])
        assert read(parallel) == parallel
        set_clock(FrozenClock(now("08T00:25")))
        paused_again = act(switched, "pause").json()
        final = act(paused_again, "finish").json()
        assert not final["paused"] and final["ended_at"] == paused_again["ended_at"]
        assert api_client.get(path + "/paused").json() == []
        restarted = act(tail, "restart").json()
        assert restarted["ended_at"] is None
        assert read(tail)["updated_at"] == tail["updated_at"]
        assert act(tail, "restart").status_code == 409
    finally:
        set_clock(previous)
