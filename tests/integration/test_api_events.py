"""REST 事件：创建、列表展开、PATCH、删除进回收站、重复 this。"""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_WINDOW = {
    "start": "2026-09-07T00:00:00+08:00",
    "end": "2026-09-08T00:00:00+08:00",
}
_OCC_WINDOW = {
    "start": "2026-09-07T00:00:00+08:00",
    "end": "2026-10-12T00:00:00+08:00",
}


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def test_events_require_auth(api_client: TestClient) -> None:
    listed = api_client.get("/api/v1/events", params=_WINDOW)
    assert listed.status_code == 401


def test_create_list_get_patch_delete_and_hashtag(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Homework #study",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    resource_id = body["id"]
    uid = body["uid"]
    assert uid
    assert body["collection_id"] == calendar_id
    assert body["etag"]
    assert body["href"]

    listed = api_client.get("/api/v1/events", params=_WINDOW)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    match = next(item for item in items if item["id"] == resource_id)
    assert match["summary"] == "Homework"
    assert "study" in match["tags"]
    assert match["instance_start"]
    assert match["instance_end"]

    by_id = api_client.get(f"/api/v1/events/{resource_id}")
    assert by_id.status_code == 200, by_id.text
    parsed = by_id.json()
    assert parsed["summary"] == "Homework"
    assert "#" not in (parsed["summary"] or "")
    assert "study" in parsed["categories"]
    assert "study" in parsed["tags"]

    uid_ref = quote(f"uid:{uid}", safe="")
    by_uid = api_client.get(f"/api/v1/events/{uid_ref}")
    assert by_uid.status_code == 200, by_uid.text
    assert by_uid.json()["id"] == resource_id

    patched = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"summary": "Homework done"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["id"] == resource_id
    after = api_client.get(f"/api/v1/events/{resource_id}")
    assert after.json()["summary"] == "Homework done"

    deleted = api_client.delete(f"/api/v1/events/{resource_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/events/{resource_id}")
    assert missing.status_code == 404
    trash = api_client.get("/api/v1/trash")
    assert trash.status_code == 200, trash.text
    assert any(item["id"] == resource_id for item in trash.json()["items"])


def test_recurring_occurrences_and_this_scope(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Weekly drill",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
            "rrule": "FREQ=WEEKLY;COUNT=4",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    occ = api_client.get(f"/api/v1/events/{resource_id}/occurrences", params=_OCC_WINDOW)
    assert occ.status_code == 200, occ.text
    instances = occ.json()["items"]
    assert len(instances) >= 4
    target = instances[1]
    recurrence_id = target["recurrence_id"]
    assert recurrence_id

    patched = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"summary": "just this", "scope": "this", "recurrence_id": recurrence_id},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    detail = api_client.get(f"/api/v1/events/{resource_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["summary"] == "Weekly drill"
    assert "just this" in body["raw_data"]
    assert "RECURRENCE-ID" in body["raw_data"]
    still = api_client.get(f"/api/v1/events/{resource_id}/occurrences", params=_OCC_WINDOW)
    assert len(still.json()["items"]) >= 4


def test_copy_event_to_another_calendar(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Original to copy",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    source = created.json()
    resource_id = source["id"]
    uid = source["uid"]
    assert uid

    dest = api_client.post(
        "/api/v1/calendars",
        json={"name": "Copy dest"},
        headers=headers,
    )
    assert dest.status_code == 201, dest.text
    dest_id = dest.json()["id"]

    copied = api_client.post(
        f"/api/v1/events/{resource_id}/copy",
        params={"to": dest_id},
        headers=headers,
    )
    assert copied.status_code == 201, copied.text
    clone = copied.json()
    assert clone["uid"]
    assert clone["uid"] != uid
    assert clone["id"] != resource_id
    assert clone["collection_id"] == dest_id

    original = api_client.get(f"/api/v1/events/{resource_id}")
    assert original.status_code == 200, original.text
    assert original.json()["uid"] == uid
    assert original.json()["summary"] == "Original to copy"

    copied_detail = api_client.get(f"/api/v1/events/{clone['id']}")
    assert copied_detail.status_code == 200, copied_detail.text
    assert copied_detail.json()["uid"] == clone["uid"]
    assert copied_detail.json()["summary"] == "Original to copy"
    assert copied_detail.json()["collection_id"] == dest_id
