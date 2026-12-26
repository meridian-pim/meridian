"""覆盖层按字段恢复与安全撤销。"""

from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings
from tests.integration.conftest import login
from tests.integration.test_api_events import _WINDOW, _seed_external_event

pytestmark = pytest.mark.integration


def test_restore_field_and_undo_conflicts(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    collection_id, event_id, _ = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/events/{event_id}"
    assert (
        api_client.patch(
            path, json={"summary": "Private title", "location": "Room 7"}, headers=headers
        ).status_code
        == 200
    )
    before_etag = api_client.get(path).json()["etag"]
    restored = api_client.post(
        path + "/overlay/clear", json={"scope": "all", "fields": ["summary"]}, headers=headers
    )
    assert restored.status_code == 200, restored.text
    token = restored.json()["undo_token"]
    assert "Private title" not in token
    result = api_client.get(path).json()
    assert result["etag"] != before_etag
    listed = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": collection_id})
    assert listed.status_code == 200, listed.text
    item = next(item for item in listed.json()["items"] if item["id"] == event_id)
    assert item["etag"] == result["etag"]
    assert result["summary"] == "Overlay school"
    assert result["location"] == "Room 7"
    undo = api_client.post(
        "/api/v1/events/overlay/undo", json={"undo_token": token}, headers=headers
    )
    assert undo.status_code == 204, undo.text
    assert api_client.get(path).json()["summary"] == "Private title"
    replay = api_client.post(
        "/api/v1/events/overlay/undo", json={"undo_token": token}, headers=headers
    )
    assert replay.status_code == 409, replay.text
    restored = api_client.post(path + "/overlay/clear", json={"scope": "all"}, headers=headers)
    assert restored.status_code == 200, restored.text
    token = restored.json()["undo_token"]
    assert api_client.patch(path, json={"summary": "New edit"}, headers=headers).status_code == 200
    conflict = api_client.post(
        "/api/v1/events/overlay/undo", json={"undo_token": token}, headers=headers
    )
    assert conflict.status_code == 409, conflict.text
    assert api_client.get(path).json()["summary"] == "New edit"


def test_task_undo_ignores_other_uid_changes(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """其他 UID 的编辑不会使待办恢复的撤销失效。"""
    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    _, event_id, task_id = _seed_external_event(integration_settings, user_id)
    task = f"/api/v1/tasks/{task_id}"
    event = f"/api/v1/events/{event_id}"
    assert api_client.patch(task, json={"summary": "Task edit"}, headers=headers).status_code == 200
    cleared = api_client.post(task + "/overlay/clear", json={"scope": "all"}, headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert (
        api_client.patch(event, json={"summary": "Other item"}, headers=headers).status_code == 200
    )
    undone = api_client.post(
        "/api/v1/tasks/overlay/undo",
        json={"undo_token": cleared.json()["undo_token"]},
        headers=headers,
    )
    assert undone.status_code == 204, undone.text
    assert api_client.get(task).json()["summary"] == "Task edit"


def test_overlapping_windows_preserve_field_priority_on_restore_and_undo(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """移除单个字段和撤销均不改变重叠窗口中其他字段的优先级。"""
    from tests.integration import test_api_events as sample

    monkeypatch.setattr(
        sample,
        "_EXT_EVENT",
        sample._EXT_EVENT.replace(b"END:VEVENT", b"RRULE:FREQ=DAILY;COUNT=5\nEND:VEVENT"),
    )
    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    collection_id, event_id, _ = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/events/{event_id}"

    def edit(day: str, **fields: str) -> None:
        result = api_client.patch(
            path, json={"scope": "this_and_future", "recurrence_id": day, **fields}, headers=headers
        )
        assert result.status_code == 200, result.text

    edit("20260907", summary="first", location="first room")
    edit("20260908", summary="second", location="second room")
    edit("20260907", summary="latest", location="latest room")

    def occurrence() -> dict[str, Any]:
        response = api_client.get(
            "/api/v1/events",
            params={
                "calendars": collection_id,
                "start": "2026-09-09T00:00:00+08:00",
                "end": "2026-09-10T00:00:00+08:00",
            },
        )
        assert response.status_code == 200, response.text
        return cast(dict[str, Any], response.json()["items"][0])

    assert (occurrence()["summary"], occurrence()["location"]) == ("latest", "latest room")
    for invalid in ("20260908T000000garbage", "20260908T0000009Z"):
        malformed = api_client.post(
            path + "/overlay/clear",
            json={"scope": "this_and_future", "recurrence_id": invalid, "fields": ["summary"]},
            headers=headers,
        )
        assert malformed.json()["error"]["code"] == "invalid_payload", malformed.text
    cleared = api_client.post(
        path + "/overlay/clear",
        json={"scope": "this_and_future", "recurrence_id": "20260908", "fields": ["summary"]},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert (occurrence()["summary"], occurrence()["location"]) == ("latest", "latest room")
    undone = api_client.post("/api/v1/events/overlay/undo", json=cleared.json(), headers=headers)
    assert undone.status_code == 204, undone.text
    assert (occurrence()["summary"], occurrence()["location"]) == ("latest", "latest room")


def test_task_restore_status_clears_completion_group(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """恢复状态时不保留个人完成进度和完成时间。"""
    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    _, _, task_id = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/tasks/{task_id}"
    done = api_client.post(path + "/complete", headers=headers)
    assert done.status_code == 200, done.text
    result = api_client.post(
        path + "/overlay/clear", json={"scope": "all", "fields": ["status"]}, headers=headers
    )
    assert result.status_code == 200, result.text
    task = api_client.get(path).json()
    assert task["status"] != "COMPLETED"
    assert task["percent_complete"] != 100
    assert task["completed"] is None


def test_overlay_collection_lock_serializes_different_uids(integration_settings: Settings) -> None:
    """同集合的不同 UID 必须在前一事务提交后才取得写锁。"""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from meridian.domain.overlay.service import OverlayService

    async def check() -> None:
        engine = create_async_engine(str(integration_settings.database_url))
        sessions = async_sessionmaker(engine)
        acquired = asyncio.Event()
        service = OverlayService()
        try:
            async with sessions() as first, sessions() as second:
                await service.lock_collection(first, 999999, 999999)

                async def second_writer() -> None:
                    await service.lock_collection(second, 999999, 999999)
                    acquired.set()

                task = asyncio.create_task(second_writer())
                try:
                    with pytest.raises(TimeoutError):
                        await asyncio.wait_for(acquired.wait(), 0.1)
                    await first.commit()
                    await asyncio.wait_for(task, 2)
                    assert acquired.is_set()
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
        finally:
            await engine.dispose()

    asyncio.run(check())


@pytest.mark.parametrize("kind", ["events", "tasks"])
def test_overlay_update_rechecks_if_match_after_waiting_for_restore(
    kind: str,
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """提交恢复后，等锁的编辑必须拒绝旧 ETag，且仍可撤销恢复。"""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from meridian.core.errors import PreconditionFailedError
    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.domain.events.schemas import PartialEventFields
    from meridian.domain.events.write import EventWriteService
    from meridian.domain.overlay.service import OverlayService
    from meridian.domain.resources.schemas import WriteMeta
    from meridian.domain.tasks.schemas import PartialTaskFields
    from meridian.domain.tasks.write import TaskWriteService

    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    _, event_id, task_id = _seed_external_event(integration_settings, user_id)
    resource_id = event_id if kind == "events" else task_id
    path = f"/api/v1/{kind}/{resource_id}"
    edited = api_client.patch(path, json={"summary": "Private"}, headers=headers)
    assert edited.status_code == 200, edited.text
    stale = WriteMeta(if_match=edited.json()["etag"])
    runtime = RuntimeSettings.defaults()
    service = EventWriteService(runtime) if kind == "events" else TaskWriteService(runtime)

    async def check() -> None:
        engine = create_async_engine(str(integration_settings.database_url))
        sessions = async_sessionmaker(engine)
        waiting = asyncio.Event()
        lock = OverlayService.lock_collection

        async def signal_lock(
            self: OverlayService, session: AsyncSession, user_id: int, collection_id: int
        ) -> None:
            waiting.set()
            await lock(self, session, user_id, collection_id)

        try:
            async with sessions() as restoring, sessions() as editing:
                undo = await service.clear_overlay(
                    restoring, user_id, resource_id, WriteMeta(), scope="all", fields=["summary"]
                )
                assert undo is not None
                monkeypatch.setattr(OverlayService, "lock_collection", signal_lock)
                if isinstance(service, EventWriteService):
                    edit = service.update(
                        editing, user_id, resource_id, PartialEventFields(summary="Stale"), stale
                    )
                else:
                    edit = service.update(
                        editing, user_id, resource_id, PartialTaskFields(summary="Stale"), stale
                    )
                pending = asyncio.create_task(edit)
                try:
                    await asyncio.wait_for(waiting.wait(), 3)
                    assert not pending.done()
                    await restoring.commit()
                    with pytest.raises(PreconditionFailedError):
                        await asyncio.wait_for(pending, 3)
                    await editing.rollback()
                    await OverlayService().undo_clear(
                        restoring,
                        user_id,
                        undo,
                        component_type="VEVENT" if kind == "events" else "VTODO",
                    )
                    await restoring.commit()
                finally:
                    if not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
        finally:
            await engine.dispose()

    asyncio.run(check())
    assert api_client.get(path).json()["summary"] == "Private"


def test_overlay_add_restore_keeps_comments_and_agrees_with_list_etag(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """恢复与撤销只修改补丁，详情和列表共享可用于编辑的 ETag。"""
    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    collection_id, _, _ = _seed_external_event(integration_settings, user_id)
    created = api_client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "calendar_id": collection_id,
            "summary": "Added",
            "dtstart": "2026-09-07",
            "time_type": "date",
        },
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    path = f"/api/v1/events/{resource_id}"
    comments = f"/api/v1/comments/event/{resource_id}"
    comment = api_client.post(comments, json={"body": "Keep me"}, headers=headers)
    assert comment.status_code == 201, comment.text
    edited = api_client.patch(path, json={"summary": "Edited"}, headers=headers)
    assert edited.status_code == 200, edited.text

    cleared = api_client.post(path + "/overlay/clear", json={"scope": "all"}, headers=headers)
    assert cleared.status_code == 200, cleared.text
    detail = api_client.get(path).json()
    assert detail["summary"] == "Added"
    assert detail["etag"] != edited.json()["etag"]
    items = api_client.get("/api/v1/events", params={**_WINDOW, "calendars": collection_id})
    assert items.status_code == 200, items.text
    assert (
        next(item for item in items.json()["items"] if item["id"] == resource_id)["etag"]
        == detail["etag"]
    )

    undone = api_client.post("/api/v1/events/overlay/undo", json=cleared.json(), headers=headers)
    assert undone.status_code == 204, undone.text
    assert api_client.get(comments).json()[0]["id"] == comment.json()["id"]
    detail = api_client.get(path).json()
    assert detail["summary"] == "Edited"
    response = api_client.patch(
        path, json={"summary": "Edited again"}, headers={**headers, "If-Match": detail["etag"]}
    )
    assert response.status_code == 200, response.text


def test_clear_rechecks_source_etag_inside_collection_lock(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """恢复等待期间更新原文会使对比面板的 ETag 过期。"""
    from sqlalchemy import update

    from meridian.db.models.resource import DavResource
    from meridian.db.session import create_engine, create_session_factory, session_scope
    from meridian.domain.overlay.service import OverlayService

    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    _, event_id, _ = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/events/{event_id}"
    assert api_client.patch(path, json={"summary": "Private"}, headers=headers).is_success
    etag = api_client.get(path + "/overlay/original").json()["etag"]
    lock = OverlayService.lock_collection

    async def change_source_then_lock(
        self: OverlayService, session: AsyncSession, user_id: int, collection_id: int
    ) -> None:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as sync_session:
                await sync_session.execute(
                    update(DavResource)
                    .where(DavResource.id == event_id)
                    .values(etag='"new-source-version"')
                )
        finally:
            await engine.dispose()
        await lock(self, session, user_id, collection_id)

    monkeypatch.setattr(OverlayService, "lock_collection", change_source_then_lock)
    restored = api_client.post(
        path + "/overlay/clear", json={"scope": "all"}, headers={**headers, "If-Match": etag}
    )
    assert restored.status_code == 412, restored.text
    assert api_client.get(path).json()["summary"] == "Private"


def test_delete_add_targets_the_collection_and_preserves_colliding_source(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """同集合出现同 UID 原文时，删除个人新增项保留原文及其个人补丁。"""
    import asyncio

    from meridian.db.session import create_engine, create_session_factory, session_scope
    from meridian.domain.overlay.apply import view_etag
    from meridian.domain.overlay.service import OverlayService

    headers = login(api_client, api_account)
    user_id = api_client.get("/api/v1/auth/me").json()["user"]["id"]
    collection_id, event_id, _ = _seed_external_event(integration_settings, user_id)
    path = f"/api/v1/events/{event_id}"
    assert api_client.patch(path, json={"summary": "Source patch"}, headers=headers).is_success
    uid = api_client.get(path).json()["uid"]

    async def add_item() -> str:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                row = await OverlayService().add(
                    session,
                    user_id,
                    collection_id=collection_id,
                    uid=uid,
                    patch={"summary": "Added", "dtstart": "2026-09-07", "time_type": "date"},
                    component_type="VEVENT",
                )
                return view_etag(None, row.overlay_rev)
        finally:
            await engine.dispose()

    etag = asyncio.run(add_item())
    add_path = f"/api/v1/calendars/{collection_id}/overlays/add"
    stale = api_client.delete(
        add_path, params={"uid": uid}, headers={**headers, "If-Match": '"old"'}
    )
    assert stale.status_code == 412, stale.text
    deleted = api_client.delete(
        add_path, params={"uid": uid}, headers={**headers, "If-Match": etag}
    )
    assert deleted.status_code == 204, deleted.text
    gone = api_client.delete(add_path, params={"uid": uid}, headers={**headers, "If-Match": etag})
    assert gone.status_code == 404, gone.text
    assert api_client.get(path).json()["summary"] == "Source patch"
