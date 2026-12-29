"""覆盖层在会话、日历、隐藏列表与原文间的边界。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from tests.integration.conftest import login
from tests.integration.test_api_events import _seed_external_event

pytestmark = pytest.mark.integration

_HIDDEN = "/api/v1/calendars/overlays/hidden"


@pytest.mark.parametrize("kind", ["events", "tasks"])
def test_hidden_overlay_is_private(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    integration_settings: Settings,
    kind: str,
) -> None:
    """从客户端操作只读资源，原文和隐藏窗口都只对本人可见。"""
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    collection, event, task = _seed_external_event(integration_settings, user_id)
    resource = event if kind == "events" else task
    path = f"/api/v1/{kind}/{resource}"
    original = f"{path}/overlay/original"
    source = api_client.get(original)
    assert source.status_code == 200, source.text
    assert source.json()["summary"]
    patched = api_client.patch(path, json={"summary": "个人标题"}, headers=headers)
    assert patched.status_code == 200, patched.text
    comparison = api_client.get(original).json()
    assert comparison["summary"] == source.json()["summary"]
    assert comparison["current_text"]["summary"] == "个人标题"
    assert comparison["available_scopes"] == ["all"]
    actual = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "private actual",
            "started_at": "2026-09-08T01:00:00Z",
            "ended_at": "2026-09-08T02:00:00Z",
            "linked_resource_id": resource,
        },
    )
    assert actual.status_code == 201, actual.text
    window = {"start": "2026-09-08T00:00:00Z", "end": "2026-09-09T00:00:00Z"}
    records = "/api/v1/time-records/calendar"
    assert (
        api_client.get(records, params=window).json()["items"][0]["linked_collection_id"]
        == collection
    )
    hidden = api_client.delete(path, headers=headers)
    assert hidden.is_success, hidden.text
    assert api_client.get(records, params=window).json()["items"] == []
    reveal = {**window, "include_hidden": "true"}
    assert api_client.get(records, params=reveal).json()["items"][0]["linked_hidden"] is True
    listing = api_client.get(_HIDDEN)
    assert listing.status_code == 200, listing.text
    (item,) = listing.json()["items"]
    assert item["collection_id"] == collection
    assert item["resource_id"] == resource
    assert item["scope"] == "all"
    assert item["can_restore"] is True
    assert item["component_type"] == ("VEVENT" if kind == "events" else "VTODO")
    api_client.cookies.clear()
    login(api_client, other_api_account)
    assert api_client.get(records, params=reveal).json()["items"] == []
    assert api_client.get(_HIDDEN).json()["items"] == []
    assert api_client.get(original).status_code == 404
    api_client.cookies.clear()
    headers = login(api_client, api_account)
    result = api_client.post(f"/api/v1/{kind}/overlay/{item['id']}/restore", headers=headers)
    assert result.status_code == 200, result.text
    assert api_client.get(_HIDDEN).json()["items"] == []
    assert api_client.get(path).json()["summary"] == "个人标题"
    assert api_client.get(records, params=window).json()["items"][0]["linked_hidden"] is False
    undo = f"/api/v1/{kind}/overlay/undo"
    token = result.json()
    api_client.cookies.clear()
    other_headers = login(api_client, other_api_account)
    assert api_client.post(undo, json=token, headers=other_headers).status_code in (
        400,
        403,
        404,
        422,
    )
    api_client.cookies.clear()
    headers = login(api_client, api_account)
    restored = api_client.post(undo, json=token, headers=headers)
    assert restored.status_code == 204, restored.text
    assert api_client.get(_HIDDEN).json()["items"][0]["resource_id"] == resource
    assert api_client.post(undo, json=token, headers=headers).status_code == 409


@pytest.mark.parametrize("single_type", [True, False])
def test_hidden_orphan_restore_availability(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    single_type: bool,
) -> None:
    """来源消失后，仅组件类型明确的隐藏项可以恢复。"""
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    collection_id, event_id, _ = _seed_external_event(integration_settings, user_id)
    assert api_client.delete(f"/api/v1/events/{event_id}", headers=headers).is_success

    async def remove_source() -> None:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                resource = await session.get(DavResource, event_id)
                collection = await session.get(DavCollection, collection_id)
                assert resource is not None and collection is not None
                resource.deleted_at = datetime.now(UTC)
                if single_type:
                    collection.supported_components = ["VEVENT"]
        finally:
            await engine.dispose()

    asyncio.run(remove_source())
    (item,) = api_client.get(_HIDDEN).json()["items"]
    assert item["component_type"] == ("VEVENT" if single_type else None)
    assert item["can_restore"] is single_type
    response = api_client.post(f"/api/v1/events/overlay/{item['id']}/restore", headers=headers)
    assert response.status_code == (200 if single_type else 409), response.text


def test_restore_one_window_keeps_siblings(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """恢复一次修改，保留其它日期；没有单次修改时禁止扩大恢复范围。"""
    from tests.integration import test_api_events as sample

    monkeypatch.setattr(
        sample,
        "_EXT_EVENT",
        sample._EXT_EVENT.replace(b"END:VEVENT", b"RRULE:FREQ=DAILY;COUNT=3\nEND:VEVENT"),
    )
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    collection, event, _ = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/events/{event}"
    query: dict[str, str | int] = {
        "calendars": collection,
        "start": "2026-09-07T00:00:00+08:00",
        "end": "2026-09-10T00:00:00+08:00",
    }

    def titles() -> dict[str, str]:
        result = api_client.get("/api/v1/events", params=query)
        assert result.status_code == 200, result.text
        return {row["recurrence_id"]: row["summary"] for row in result.json()["items"]}

    for day in ("20260907", "20260908"):
        edited = api_client.patch(
            path, json={"scope": "this", "recurrence_id": day, "summary": day}, headers=headers
        )
        assert edited.status_code == 200, edited.text
    comparison = api_client.get(
        path + "/overlay/original", params={"recurrence_id": "20260907"}
    ).json()
    etag = comparison["etag"]
    listed = api_client.get("/api/v1/events", params=query)
    assert {row["etag"] for row in listed.json()["items"]} == {etag}
    assert api_client.get(path).json()["etag"] == etag
    edited = api_client.patch(
        path,
        json={"scope": "this", "recurrence_id": "20260908", "location": "Latest"},
        headers={**headers, "If-Match": etag},
    )
    assert edited.status_code == 200, edited.text
    assert comparison["available_scopes"] == ["this", "all"]
    assert comparison["current_text"]["summary"] == "20260907"
    assert titles()["20260907"] == "20260907"
    payload = {"scope": "this", "recurrence_id": "20260907"}
    stale = api_client.post(
        path + "/overlay/clear", json=payload, headers={**headers, "If-Match": etag}
    )
    assert stale.status_code == 412, stale.text
    refreshed = api_client.get(
        path + "/overlay/original", params={"recurrence_id": "20260907"}
    ).json()
    cleared = api_client.post(
        path + "/overlay/clear", json=payload, headers={**headers, "If-Match": refreshed["etag"]}
    )
    assert cleared.status_code == 200, cleared.text
    assert titles() == {
        "20260907": "Overlay school",
        "20260908": "20260908",
        "20260909": "Overlay school",
    }
    assert (
        api_client.post(path + "/overlay/clear", json=payload, headers=headers).status_code == 404
    )
    assert titles()["20260908"] == "20260908"
    undone = api_client.post("/api/v1/events/overlay/undo", json=cleared.json(), headers=headers)
    assert undone.status_code == 204, undone.text
    assert titles()["20260907"] == "20260907"
