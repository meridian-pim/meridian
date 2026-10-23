"""REST 资源评论：目标隔离、CRUD、时间顺序与 overlay-add 关联。"""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource_comment import ResourceComment
from meridian.db.models.user import User
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import CollectionType, SourceType
from meridian.domain.overlay.service import OverlayService
from tests.integration.conftest import login

pytestmark = pytest.mark.integration


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(next(item["id"] for item in calendars if item["slug"] == "calendar"))


def _addressbook_id(client: TestClient) -> int:
    books = client.get("/api/v1/addressbooks").json()["items"]
    return int(next(item["id"] for item in books if item["slug"] == "contacts"))


def test_comment_crud_order_and_resource_etag(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    event = api_client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "calendar_id": _calendar_id(api_client),
            "summary": "Comment target",
            "dtstart": "2026-10-23T09:00:00+08:00",
            "dtend": "2026-10-23T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
    )
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]
    etag = event.json()["etag"]
    target = f"/api/v1/comments/event/{event_id}"

    first = api_client.post(target, headers=headers, json={"body": "**first**"})
    second = api_client.post(target, headers=headers, json={"body": "second"})
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text

    listed = api_client.get(target)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()] == [first.json()["id"], second.json()["id"]]

    edited = api_client.patch(
        f"{target}/{first.json()['id']}", headers=headers, json={"body": "updated"}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["body"] == "updated"
    assert edited.json()["created_at"] == first.json()["created_at"]

    deleted = api_client.delete(f"{target}/{second.json()['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert [item["id"] for item in api_client.get(target).json()] == [first.json()["id"]]
    assert api_client.get(f"/api/v1/events/{event_id}").json()["etag"] == etag

    task = api_client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "calendar_id": _calendar_id(api_client),
            "summary": "Comment task target",
            "due": "2026-10-23",
            "time_type": "date",
        },
    )
    assert task.status_code == 201, task.text
    task_target = f"/api/v1/comments/task/{task.json()['id']}"
    task_comment = api_client.post(task_target, headers=headers, json={"body": "Task comment"})
    assert task_comment.status_code == 201, task_comment.text


def test_contact_comments_and_target_mismatch(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    headers = login(api_client, api_account)
    contact = api_client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"addressbook_id": _addressbook_id(api_client), "fn": "Comment target"},
    )
    assert contact.status_code == 201, contact.text
    target = f"/api/v1/comments/contact/{contact.json()['id']}"
    created = api_client.post(target, headers=headers, json={"body": "Contact note"})
    assert created.status_code == 201, created.text
    uid_ref = quote(f"uid:{contact.json()['uid']}", safe="")
    uid_target = f"/api/v1/comments/contact/{uid_ref}"
    uid_comment = api_client.post(uid_target, headers=headers, json={"body": "Contact UID comment"})
    assert uid_comment.status_code == 201, uid_comment.text

    wrong_target = api_client.patch(
        f"/api/v1/comments/event/{contact.json()['id']}/{created.json()['id']}",
        headers=headers,
        json={"body": "should not move"},
    )
    assert wrong_target.status_code == 404

    other_headers = login(api_client, other_api_account)
    hidden = api_client.get(target, headers=other_headers)
    assert hidden.status_code == 404


async def _create_overlay_add(
    integration_settings: Settings,
    api_account: tuple[str, str],
) -> tuple[str, int]:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await session.scalar(select(User).where(User.username == username))
            assert user is not None
            calendar = DavCollection(
                user_id=user.id,
                type=CollectionType.CALENDAR,
                slug=f"comments-{user.id}",
                name="Comment overlay calendar",
                source_type=SourceType.EXTERNAL,
                supported_components=["VEVENT", "VTODO"],
            )
            session.add(calendar)
            await session.flush()
            add = await OverlayService().add(
                session,
                user.id,
                collection_id=calendar.id,
                patch={
                    "dtstart": "2026-10-23T09:00:00+08:00",
                    "summary": "Overlay comment target",
                },
            )
            return add.uid, add.id
    finally:
        await engine.dispose()


async def test_overlay_add_comments(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    uid, overlay_id = await _create_overlay_add(integration_settings, api_account)
    uid_ref = quote(f"uid:{uid}", safe="")
    target = f"/api/v1/comments/event/{uid_ref}"
    created = api_client.post(target, headers=headers, json={"body": "Overlay comment"})
    assert created.status_code == 201, created.text
    listed = api_client.get(target)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == created.json()["id"]
    edited = api_client.patch(
        f"{target}/{created.json()['id']}", headers=headers, json={"body": "Updated overlay"}
    )
    assert edited.status_code == 200, edited.text
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            stored = await session.get(ResourceComment, created.json()["id"])
            assert stored is not None
            assert stored.overlay_id == overlay_id
            assert stored.resource_id is None
    finally:
        await engine.dispose()
    deleted = api_client.delete(f"{target}/{created.json()['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text
