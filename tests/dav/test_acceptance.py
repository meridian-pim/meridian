"""Phase 1 验收标准 2–7（不依赖真机）。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from meridian.core.config import Settings
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.version import ResourceVersion
from meridian.db.session import create_engine, create_session_factory
from meridian.db.types import CollectionType, SourceType
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService

pytestmark = pytest.mark.dav

VEVENT = (
    b"BEGIN:VCALENDAR\n"
    b"VERSION:2.0\n"
    b"BEGIN:VEVENT\n"
    b"UID:accept-event@meridian.test\n"
    b"DTSTART:20260901T010000Z\n"
    b"DTEND:20260901T020000Z\n"
    b"SUMMARY:created\n"
    b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC\n"
    b"END:VEVENT\n"
    b"END:VCALENDAR\n"
)

VEVENT_UPDATED = VEVENT.replace(b"SUMMARY:created", b"SUMMARY:updated")

VTODO = (
    b"BEGIN:VCALENDAR\n"
    b"VERSION:2.0\n"
    b"BEGIN:VTODO\n"
    b"UID:accept-todo@meridian.test\n"
    b"DTSTART:20260901T010000Z\n"
    b"DUE:20260901T180000Z\n"
    b"SUMMARY:remind me\n"
    b"STATUS:NEEDS-ACTION\n"
    b"END:VTODO\n"
    b"END:VCALENDAR\n"
)

_PROPFIND_DEPTH1 = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:"><D:prop><D:getetag/></D:prop></D:propfind>'
)


def _cal(username: str, href: str | None = None) -> str:
    base = f"/dav/calendars/{username}/calendar/"
    return base if href is None else f"{base}{href}"


def _put(
    client: TestClient,
    auth: dict[str, str],
    url: str,
    body: bytes,
    extra: dict[str, str] | None = None,
) -> Any:
    headers = {**auth, "Content-Type": "text/calendar", **(extra or {})}
    return client.put(url, content=body, headers=headers)


async def _load(settings: Settings, username: str, href: str) -> tuple[DavResource | None, int]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().get_by_slug(
                session, user.id, CollectionType.CALENDAR, "calendar"
            )
            resource = await ResourceRepository().get_by_href(session, collection.id, href)
            if resource is None:
                return None, 0
            count = await session.scalar(
                select(func.count())
                .select_from(ResourceVersion)
                .where(ResourceVersion.resource_id == resource.id)
            )
            await session.refresh(resource)
            return resource, int(count or 0)
    finally:
        await engine.dispose()


async def test_create_event_persists_row_and_version_1(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    href = "accept-create.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VEVENT)
    assert created.status_code == 201
    resource, versions = await _load(integration_settings, username, href)
    assert resource is not None
    assert resource.deleted_at is None
    assert versions == 1
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in resource.raw_data


async def test_modify_event_bumps_version_and_etag(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    href = "accept-update.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VEVENT)
    assert created.status_code == 201
    etag = created.headers["etag"]
    updated = _put(
        dav_client,
        dav_auth_header,
        _cal(username, href),
        VEVENT_UPDATED,
        extra={"If-Match": etag},
    )
    assert updated.status_code == 204
    assert updated.headers["etag"] != etag
    resource, versions = await _load(integration_settings, username, href)
    assert resource is not None
    assert versions == 2
    assert "SUMMARY:updated" in resource.raw_data


async def test_delete_event_tombstone_hidden_from_depth1(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    href = "accept-delete.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VEVENT)
    assert created.status_code == 201
    deleted = dav_client.request(
        "DELETE",
        _cal(username, href),
        headers={**dav_auth_header, "If-Match": created.headers["etag"]},
    )
    assert deleted.status_code == 204

    listed = dav_client.request(
        "PROPFIND",
        _cal(username),
        headers={**dav_auth_header, "Depth": "1"},
        content=_PROPFIND_DEPTH1,
    )
    assert listed.status_code == 207
    assert href.encode() not in listed.content

    resource, _versions = await _load(integration_settings, username, href)
    assert resource is not None
    assert resource.deleted_at is not None


async def test_vtodo_roundtrip(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = "accept-todo.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VTODO)
    assert created.status_code == 201
    fetched = dav_client.get(_cal(username, href), headers=dav_auth_header)
    assert fetched.status_code == 200
    assert "BEGIN:VTODO" in fetched.text
    assert "component=VTODO" in fetched.headers["content-type"]


async def test_stale_if_match_returns_412(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = "accept-conflict.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VEVENT)
    stale = created.headers["etag"]
    first = _put(
        dav_client,
        dav_auth_header,
        _cal(username, href),
        VEVENT_UPDATED,
        extra={"If-Match": stale},
    )
    assert first.status_code == 204
    second = _put(
        dav_client,
        dav_auth_header,
        _cal(username, href),
        VEVENT.replace(b"SUMMARY:created", b"SUMMARY:lost-update"),
        extra={"If-Match": stale},
    )
    assert second.status_code == 412
    fetched = dav_client.get(_cal(username, href), headers=dav_auth_header)
    assert b"SUMMARY:lost-update" not in fetched.content
    assert b"SUMMARY:updated" in fetched.content


async def test_x_apple_preserved_in_raw_data(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    href = "accept-xapple.ics"
    created = _put(dav_client, dav_auth_header, _cal(username, href), VEVENT)
    assert created.status_code == 201
    resource, _versions = await _load(integration_settings, username, href)
    assert resource is not None
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in resource.raw_data


async def test_tenant_cannot_put_on_other_users_calendar(
    dav_client: TestClient,
    dav_auth_header: dict[str, str],
) -> None:
    response = _put(
        dav_client,
        dav_auth_header,
        "/dav/calendars/someone-else/calendar/x.ics",
        VEVENT,
    )
    assert response.status_code == 403


async def test_put_readonly_collection_forbidden(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            session.add(
                DavCollection(
                    user_id=user.id,
                    type=CollectionType.CALENDAR,
                    slug="external-mirror",
                    name="External",
                    source_type=SourceType.EXTERNAL,
                    supported_components=["VEVENT", "VTODO"],
                )
            )
            await session.commit()
    finally:
        await engine.dispose()

    response = _put(
        dav_client,
        dav_auth_header,
        f"/dav/calendars/{username}/external-mirror/x.ics",
        VEVENT,
    )
    assert response.status_code == 403
