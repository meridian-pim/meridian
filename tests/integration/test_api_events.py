"""REST 事件：创建、列表展开、PATCH、删除进回收站、重复 this。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from meridian.core.config import Settings
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.external import ExternalSource
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ActorType, ChangeSource, CollectionType, GeneratedKind, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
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
            "description": "master description",
            "location": "master room",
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
        json={
            "summary": "just this",
            "location": "",
            "description": "changed description",
            "priority": 2,
            "status": "CONFIRMED",
            "scope": "this",
            "recurrence_id": recurrence_id,
        },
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

    listed = api_client.get("/api/v1/events", params=_OCC_WINDOW)
    assert listed.status_code == 200, listed.text
    items = [item for item in listed.json()["items"] if item["id"] == resource_id]
    changed = next(item for item in items if item["recurrence_id"] == recurrence_id)
    assert changed["summary"] == "just this"
    assert changed["location"] is None
    assert changed["priority"] == 2
    assert changed["status"] == "CONFIRMED"
    assert all(item["summary"] == "Weekly drill" for item in items if item is not changed)
    assert all(item["location"] == "master room" for item in items if item is not changed)
    searched = api_client.get("/api/v1/events", params={**_OCC_WINDOW, "q": "just this"})
    assert any(item["recurrence_id"] == recurrence_id for item in searched.json()["items"])

    description_search = api_client.get(
        "/api/v1/events", params={**_OCC_WINDOW, "q": "changed description"}
    )
    assert any(
        item["recurrence_id"] == recurrence_id for item in description_search.json()["items"]
    )

    cleared = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"summary": "", "scope": "this", "recurrence_id": recurrence_id},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    listed = api_client.get("/api/v1/events", params=_OCC_WINDOW)
    changed = next(
        item
        for item in listed.json()["items"]
        if item["id"] == resource_id and item["recurrence_id"] == recurrence_id
    )
    assert changed["summary"] is None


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


def test_copy_event_to_same_calendar(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Same calendar copy",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    source = created.json()

    copied = api_client.post(
        f"/api/v1/events/{source['id']}/copy",
        params={"to": calendar_id},
        headers=headers,
    )
    assert copied.status_code == 201, copied.text
    clone = copied.json()
    assert clone["id"] != source["id"]
    assert clone["uid"] != source["uid"]
    assert clone["collection_id"] == calendar_id


def _import_ics(
    client: TestClient,
    headers: dict[str, str],
    calendar_id: int,
    payload: bytes,
    filename: str,
) -> None:
    imported = client.post(
        "/api/v1/import",
        data={"collection_id": str(calendar_id), "on_conflict": "overwrite"},
        files={"file": (filename, payload, "text/calendar")},
        headers=headers,
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["failed"] == 0
    assert body["created"] + body["overwritten"] >= 1


def test_reminder_create_patch_and_clear(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Remind me",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
            "location": "Library",
            "reminder_minutes": 15,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    detail = api_client.get(f"/api/v1/events/{resource_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["alarm_complexity"] == "simple"
    assert body["reminder_minutes"] == 15
    assert "BEGIN:VALARM" in body["raw_data"]
    assert "ACTION:DISPLAY" in body["raw_data"]

    listed = api_client.get("/api/v1/events", params=_WINDOW)
    match = next(item for item in listed.json()["items"] if item["id"] == resource_id)
    assert match["location"] == "Library"
    assert match["time_type"] == "zoned"
    assert match["is_all_day"] is False
    assert match["tzid"] == "Asia/Shanghai"
    assert match["is_recurring"] is False
    assert match["has_alarms"] is True
    assert match["due"] is None
    assert match["priority"] is None
    assert match["percent_complete"] is None
    assert match["collection_name"]
    assert "collection_color" in match

    patched = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"reminder_minutes": 60},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    after = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert after["reminder_minutes"] == 60
    assert after["alarm_complexity"] == "simple"

    cleared = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"reminder_minutes": None},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    gone = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert gone["alarm_complexity"] == "none"
    assert gone["reminder_minutes"] is None
    assert "BEGIN:VALARM" not in gone["raw_data"]


def test_create_and_patch_event_priority(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Priority event",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
            "priority": 1,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    detail = api_client.get(f"/api/v1/events/{resource_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["priority"] == 1
    assert "PRIORITY:1" in body["raw_data"]

    patched = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"priority": 5},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    after = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert after["priority"] == 5
    assert "PRIORITY:5" in after["raw_data"]

    omitted = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"summary": "Priority event kept"},
        headers=headers,
    )
    assert omitted.status_code == 200, omitted.text
    kept = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert kept["priority"] == 5
    assert kept["summary"] == "Priority event kept"

    cleared = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"priority": None},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    gone = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert gone["priority"] is None
    assert "PRIORITY:" not in gone["raw_data"]


def test_complex_alarm_survives_legacy_reminder_and_unrelated_patches(
    api_client: TestClient,
    api_account: tuple[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    _import_ics(
        api_client,
        headers,
        calendar_id,
        ics_fixture("korganizer-alarm.ics"),
        "korganizer-alarm.ics",
    )
    uid_path = quote("uid:korganizer-alarm@meridian.test", safe="")
    detail = api_client.get(f"/api/v1/events/{uid_path}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    resource_id = body["id"]
    assert body["alarm_complexity"] == "complex"
    assert body["reminder_minutes"] is None
    original_alarm = body["raw_data"]
    assert "BEGIN:VALARM" in original_alarm
    assert "REPEAT:2" in original_alarm
    assert "X-KDE-KCALCORE-ENABLED" in original_alarm

    added = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"reminder_minutes": 10},
        headers=headers,
    )
    assert added.status_code == 200, added.text
    after_add = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert after_add["alarm_complexity"] == "complex"
    assert after_add["unsupported_alarm_count"] == 1
    assert after_add["alarms"] == [
        {
            "trigger_type": "relative",
            "offset_minutes": -10,
            "related": "START",
            "at": None,
        }
    ]
    assert "REPEAT:2" in after_add["raw_data"]
    assert "DURATION:PT15M" in after_add["raw_data"]
    assert "X-KDE-KCALCORE-ENABLED:TRUE" in after_add["raw_data"]

    cleared = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"reminder_minutes": None},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    after_clear = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert after_clear["alarms"] == []
    assert after_clear["alarm_complexity"] == "complex"
    assert after_clear["unsupported_alarm_count"] == 1
    assert after_clear["raw_data"].count("BEGIN:VALARM") == 1
    assert "REPEAT:2" in after_clear["raw_data"]
    assert "DURATION:PT15M" in after_clear["raw_data"]
    assert "X-KDE-KCALCORE-ENABLED:TRUE" in after_clear["raw_data"]

    renamed = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"summary": "still complex"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    after = api_client.get(f"/api/v1/events/{resource_id}").json()
    assert after["summary"] == "still complex"
    assert after["alarm_complexity"] == "complex"
    assert "BEGIN:VALARM" in after["raw_data"]
    assert "REPEAT:2" in after["raw_data"]
    assert "DURATION:PT15M" in after["raw_data"]
    assert "X-KDE-KCALCORE-ENABLED:TRUE" in after["raw_data"]


def test_apple_simple_alarm_via_import(
    api_client: TestClient,
    api_account: tuple[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    _import_ics(
        api_client,
        headers,
        calendar_id,
        ics_fixture("apple-event-rrule-alarm.ics"),
        "apple-event-rrule-alarm.ics",
    )
    uid_path = quote("uid:apple-event-rrule-alarm@meridian.test", safe="")
    detail = api_client.get(f"/api/v1/events/{uid_path}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["alarm_complexity"] == "simple"
    assert body["reminder_minutes"] == 60
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in body["raw_data"]


def test_patch_moves_event_across_calendars(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": "Drag me",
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
    source_etag = source["etag"]

    dest = api_client.post(
        "/api/v1/calendars",
        json={"name": "Move dest", "color": "#112233"},
        headers=headers,
    )
    assert dest.status_code == 201, dest.text
    dest_id = dest.json()["id"]
    dest_name = dest.json()["name"]
    source_seq = next(
        item["sync_seq"]
        for item in api_client.get("/api/v1/calendars").json()["items"]
        if item["id"] == calendar_id
    )
    dest_seq = dest.json()["sync_seq"]

    moved = api_client.patch(
        f"/api/v1/events/{resource_id}",
        json={"calendar_id": dest_id},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["id"] == resource_id
    assert body["uid"] == uid
    assert body["collection_id"] == dest_id
    assert body["etag"] == source_etag

    detail = api_client.get(f"/api/v1/events/{resource_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["collection_id"] == dest_id
    assert detail.json()["uid"] == uid
    assert detail.json()["summary"] == "Drag me"

    source_list = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": calendar_id})
    assert all(item["id"] != resource_id for item in source_list.json()["items"])
    dest_list = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": dest_id})
    match = next(item for item in dest_list.json()["items"] if item["id"] == resource_id)
    assert match["collection_id"] == dest_id
    assert match["collection_name"] == dest_name
    assert match["collection_color"] == "#112233"

    calendars = {item["id"]: item for item in api_client.get("/api/v1/calendars").json()["items"]}
    assert calendars[calendar_id]["sync_seq"] > source_seq
    assert calendars[dest_id]["sync_seq"] > dest_seq


_HL_EVENT = (
    b"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
    b"UID:overlay-hl@meridian.test\nDTSTART;VALUE=DATE:20260907\n"
    b"DTEND;VALUE=DATE:20260908\nSUMMARY:Overlay birthday\n"
    b"END:VEVENT\nEND:VCALENDAR\n"
)
_EXT_EVENT = (
    b"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
    b"UID:overlay-ext@meridian.test\nDTSTART;VALUE=DATE:20260907\n"
    b"DTEND;VALUE=DATE:20260908\nSUMMARY:Overlay school\n"
    b"END:VEVENT\nEND:VCALENDAR\n"
)
_EXT_TODO = (
    b"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VTODO\n"
    b"UID:overlay-todo@meridian.test\nDUE;VALUE=DATE:20260907\n"
    b"SUMMARY:Overlay homework\nSTATUS:NEEDS-ACTION\n"
    b"END:VTODO\nEND:VCALENDAR\n"
)


def test_list_overlays_generated_and_external(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    runtime = RuntimeSettings.defaults()

    async def _seed() -> tuple[int, int]:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                highlights = await session.scalar(
                    select(DavCollection).where(
                        DavCollection.user_id == user_id,
                        DavCollection.slug == runtime.collections.default_highlights_slug,
                        DavCollection.deleted_at.is_(None),
                    )
                )
                assert highlights is not None
                ext = await CollectionService().create_with_slug(
                    session,
                    user_id=user_id,
                    collection_type=CollectionType.CALENDAR,
                    slug="external-overlay",
                    name="School",
                    supported_components=["VEVENT", "VTODO"],
                    source_type=SourceType.EXTERNAL,
                    runtime=runtime,
                )
                source = ExternalSource(
                    user_id=user_id,
                    name="school",
                    kind="caldav",
                    base_url="https://cal.example.test/",
                )
                session.add(source)
                await session.flush()
                resources = ResourceService(runtime)
                await resources.put(
                    session,
                    collection_id=highlights.id,
                    href=new_href(),
                    raw_data=_HL_EVENT,
                    generated_kind=GeneratedKind.BIRTHDAY,
                    meta=WriteMeta(actor_type=ActorType.SYSTEM, source=ChangeSource.JOB),
                )
                await resources.put(
                    session,
                    collection_id=ext.id,
                    href=new_href(),
                    raw_data=_EXT_EVENT,
                    external_source_id=source.id,
                    external_href="/remote/school.ics",
                    meta=WriteMeta(
                        actor_type=ActorType.EXTERNAL,
                        actor_id=source.id,
                        source=ChangeSource.SYNC,
                    ),
                )
                await resources.put(
                    session,
                    collection_id=ext.id,
                    href=new_href(),
                    raw_data=_EXT_TODO,
                    external_source_id=source.id,
                    external_href="/remote/homework.ics",
                    meta=WriteMeta(
                        actor_type=ActorType.EXTERNAL,
                        actor_id=source.id,
                        source=ChangeSource.SYNC,
                    ),
                )
                return highlights.id, ext.id
        finally:
            await engine.dispose()

    highlights_id, ext_id = asyncio.run(_seed())
    events = api_client.get("/api/v1/events", params=_WINDOW)
    assert events.status_code == 200, events.text
    summaries = {item["summary"] for item in events.json()["items"]}
    collections = {item["collection_id"] for item in events.json()["items"]}
    assert "Overlay birthday" in summaries
    assert "Overlay school" in summaries
    assert highlights_id in collections
    assert ext_id in collections

    tasks = api_client.get(
        "/api/v1/tasks",
        params={"view": "all", "start": _WINDOW["start"], "end": _WINDOW["end"]},
    )
    assert tasks.status_code == 200, tasks.text
    task = next(item for item in tasks.json()["items"] if item["summary"] == "Overlay homework")
    assert task["collection_id"] == ext_id


def _seed_external_event(integration_settings: Settings, user_id: int) -> tuple[int, int, int]:
    runtime = RuntimeSettings.defaults()

    async def _seed() -> tuple[int, int, int]:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                ext = await CollectionService().create_with_slug(
                    session,
                    user_id=user_id,
                    collection_type=CollectionType.CALENDAR,
                    slug=f"ext-ov-{new_href().split('.')[0]}",
                    name="School overlay",
                    supported_components=["VEVENT", "VTODO"],
                    source_type=SourceType.EXTERNAL,
                    runtime=runtime,
                )
                source = ExternalSource(
                    user_id=user_id,
                    name="school-overlay",
                    kind="caldav",
                    base_url="https://cal.example.test/overlay/",
                )
                session.add(source)
                await session.flush()
                resources = ResourceService(runtime)
                event = await resources.put(
                    session,
                    collection_id=ext.id,
                    href=new_href(),
                    raw_data=_EXT_EVENT,
                    external_source_id=source.id,
                    external_href="/remote/school-overlay.ics",
                    meta=WriteMeta(
                        actor_type=ActorType.EXTERNAL,
                        actor_id=source.id,
                        source=ChangeSource.SYNC,
                    ),
                )
                todo = await resources.put(
                    session,
                    collection_id=ext.id,
                    href=new_href(),
                    raw_data=_EXT_TODO,
                    external_source_id=source.id,
                    external_href="/remote/homework-overlay.ics",
                    meta=WriteMeta(
                        actor_type=ActorType.EXTERNAL,
                        actor_id=source.id,
                        source=ChangeSource.SYNC,
                    ),
                )
                return ext.id, event.resource_id, todo.resource_id
        finally:
            await engine.dispose()

    return asyncio.run(_seed())


async def _live_resource_count(settings: Settings, collection_id: int) -> int:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            value = await session.scalar(
                select(func.count())
                .select_from(DavResource)
                .where(
                    DavResource.collection_id == collection_id,
                    DavResource.deleted_at.is_(None),
                )
            )
            return int(value or 0)
    finally:
        await engine.dispose()


async def _resource_etag_raw(settings: Settings, resource_id: int) -> tuple[str, str]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            row = await session.get(DavResource, resource_id)
            assert row is not None
            return str(row.etag), str(row.raw_data)
    finally:
        await engine.dispose()


def test_readonly_patch_keeps_raw_and_marks_overlay(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    ext_id, event_id, _todo_id = _seed_external_event(integration_settings, user_id)
    original_etag, original_raw = asyncio.run(_resource_etag_raw(integration_settings, event_id))

    before = api_client.get(f"/api/v1/events/{event_id}")
    assert before.status_code == 200, before.text
    assert before.json()["summary"] == "Overlay school"
    assert before.json()["raw_data"] == original_raw

    patched = api_client.patch(
        f"/api/v1/events/{event_id}",
        json={"summary": "Patched school"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text

    after = api_client.get(f"/api/v1/events/{event_id}")
    assert after.status_code == 200, after.text
    body = after.json()
    assert body["summary"] == "Patched school"
    assert body["raw_data"] == original_raw
    stored_etag, stored_raw = asyncio.run(_resource_etag_raw(integration_settings, event_id))
    assert stored_etag == original_etag
    assert stored_raw == original_raw

    listed = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": ext_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["items"] if item["id"] == event_id)
    assert match["overlay"] == "patch"
    assert match["overlay_hidden"] is False
    assert match["summary"] == "Patched school"
    assert match["etag"] != original_etag

    cleared = api_client.post(f"/api/v1/events/{event_id}/overlay/clear", json={}, headers=headers)
    assert cleared.status_code == 204, cleared.text
    restored = api_client.get(f"/api/v1/events/{event_id}").json()
    assert restored["summary"] == "Overlay school"
    assert restored["raw_data"] == original_raw


def test_readonly_second_patch_merges_overlay(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    """已有 overlay 后再 PATCH（GitLab #41）。"""
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    _ext_id, event_id, _todo_id = _seed_external_event(integration_settings, user_id)
    original_raw = api_client.get(f"/api/v1/events/{event_id}").json()["raw_data"]

    first = api_client.patch(
        f"/api/v1/events/{event_id}",
        json={"summary": "First patch"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    first_etag = first.json()["etag"]

    second = api_client.patch(
        f"/api/v1/events/{event_id}",
        json={"summary": "Second patch", "location": "Room B"},
        headers={**headers, "If-Match": first_etag},
    )
    assert second.status_code == 200, second.text
    assert second.json()["etag"] != first_etag

    detail = api_client.get(f"/api/v1/events/{event_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["summary"] == "Second patch"
    assert body["location"] == "Room B"
    assert body["raw_data"] == original_raw
    assert body["etag"] == second.json()["etag"]


def test_readonly_delete_hides_in_list(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    ext_id, event_id, _todo_id = _seed_external_event(integration_settings, user_id)
    original_raw = api_client.get(f"/api/v1/events/{event_id}").json()["raw_data"]

    deleted = api_client.delete(f"/api/v1/events/{event_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text

    listed = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": ext_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["items"] if item["id"] == event_id)
    assert match["overlay"] == "hide"
    assert match["overlay_hidden"] is True
    detail = api_client.get(f"/api/v1/events/{event_id}").json()
    assert detail["raw_data"] == original_raw


def test_readonly_overlay_add_appears_without_dav_row(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    ext_id, _event_id, _todo_id = _seed_external_event(integration_settings, user_id)
    before_count = asyncio.run(_live_resource_count(integration_settings, ext_id))

    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": ext_id,
            "summary": "Overlay extra class",
            "dtstart": "2026-09-07T11:00:00+08:00",
            "dtend": "2026-09-07T12:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert isinstance(body["id"], str)
    assert str(body["id"]).startswith("uid:")
    assert body["collection_id"] == ext_id
    after_count = asyncio.run(_live_resource_count(integration_settings, ext_id))
    assert after_count == before_count

    listed = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": ext_id})
    assert listed.status_code == 200, listed.text
    match = next(item for item in listed.json()["items"] if item["id"] == body["id"])
    assert match["overlay"] == "add"
    assert match["collection_id"] == ext_id
    assert match["summary"] == "Overlay extra class"

    cleared = api_client.post(
        f"/api/v1/events/{quote(str(body['id']), safe='')}/overlay/clear",
        json={},
        headers=headers,
    )
    assert cleared.status_code == 204, cleared.text
    after_clear = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": ext_id})
    assert all(item["id"] != body["id"] for item in after_clear.json()["items"])
