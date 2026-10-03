"""Phase 1 验收标准 2–7（不依赖真机）。"""

from __future__ import annotations

import base64
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from meridian.core.config import Settings
from meridian.dav.webdav.xml import NS_CS, NS_DAV, parse_xml, qn
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.version import ResourceVersion
from meridian.db.session import create_engine, create_session_factory
from meridian.db.types import CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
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

_PROPFIND_SYNC = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop><D:sync-token/><CS:getctag/></D:prop></D:propfind>"
)

VEVENT_DAILY = (
    b"BEGIN:VCALENDAR\n"
    b"VERSION:2.0\n"
    b"BEGIN:VEVENT\n"
    b"UID:overlay-daily@meridian.test\n"
    b"DTSTART:20260901T010000Z\n"
    b"DTEND:20260901T020000Z\n"
    b"RRULE:FREQ=DAILY;COUNT=3\n"
    b"SUMMARY:series\n"
    b"END:VEVENT\n"
    b"END:VCALENDAR\n"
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


async def _load(
    settings: Settings, username: str, href: str, *, slug: str = "calendar"
) -> tuple[DavResource | None, int]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().get_by_slug(
                session, user.id, CollectionType.CALENDAR, slug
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


def _basic(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _sync_props(
    client: TestClient, auth: dict[str, str], username: str, slug: str
) -> tuple[str, str]:
    response = client.request(
        "PROPFIND",
        f"/dav/calendars/{username}/{slug}/",
        headers={**auth, "Depth": "0"},
        content=_PROPFIND_SYNC,
    )
    assert response.status_code == 207
    tree = parse_xml(response.content)
    token_el = tree.find(f".//{qn(NS_DAV, 'sync-token')}")
    ctag_el = tree.find(f".//{qn(NS_CS, 'getctag')}")
    token = "" if token_el is None or token_el.text is None else token_el.text.strip()
    ctag = "" if ctag_el is None or ctag_el.text is None else ctag_el.text.strip()
    return token, ctag


async def _collection_sync_seq(settings: Settings, username: str, slug: str) -> int:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().get_by_slug(
                session, user.id, CollectionType.CALENDAR, slug
            )
            return int(collection.sync_seq)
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


async def test_overlay_view_put_does_not_touch_raw_or_sync_seq(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _overlay_password = dav_account
    href = "mirror.ics"
    slug = "external-mirror"
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            original = await UserService().create_dav_password(
                session, username=username, label="original-view", show_original=True
            )
            original_password = original.password
            collection = DavCollection(
                user_id=user.id,
                type=CollectionType.CALENDAR,
                slug=slug,
                name="External",
                source_type=SourceType.EXTERNAL,
                supported_components=["VEVENT", "VTODO"],
            )
            session.add(collection)
            await session.flush()
            runtime = RuntimeSettings.defaults()
            await ResourceService(runtime).put(
                session,
                collection_id=collection.id,
                href=href,
                raw_data=VEVENT,
                meta=WriteMeta(actor_type="external", source="sync"),
            )
            await session.commit()
    finally:
        await engine.dispose()

    overlay_auth = dav_auth_header
    original_auth = _basic(username, original_password)
    url = f"/dav/calendars/{username}/{slug}/{href}"
    seq_before = await _collection_sync_seq(integration_settings, username, slug)
    original_token_before, original_ctag_before = _sync_props(
        dav_client, original_auth, username, slug
    )
    overlay_token_before, overlay_ctag_before = _sync_props(
        dav_client, overlay_auth, username, slug
    )

    original_get = dav_client.get(url, headers=original_auth)
    overlay_get_before = dav_client.get(url, headers=overlay_auth)
    assert original_get.status_code == 200
    assert overlay_get_before.status_code == 200
    assert original_get.content == overlay_get_before.content

    patched = VEVENT.replace(b"SUMMARY:created", b"SUMMARY:overlaid")
    overlay_put = _put(dav_client, overlay_auth, url, patched)
    assert overlay_put.status_code in {201, 204}
    original_put = _put(dav_client, original_auth, url, patched)
    assert original_put.status_code == 403

    overlay_get = dav_client.get(url, headers=overlay_auth)
    original_get_after = dav_client.get(url, headers=original_auth)
    assert overlay_get.status_code == 200
    assert original_get_after.status_code == 200
    assert b"SUMMARY:overlaid" in overlay_get.content
    assert b"SUMMARY:created" in original_get_after.content
    assert overlay_get.content != original_get_after.content

    resource, versions = await _load(integration_settings, username, href, slug=slug)
    assert resource is not None
    assert "SUMMARY:created" in resource.raw_data
    assert "CANCELLED" not in resource.raw_data
    assert versions == 1
    assert await _collection_sync_seq(integration_settings, username, slug) == seq_before

    original_token, original_ctag = _sync_props(dav_client, original_auth, username, slug)
    overlay_token, overlay_ctag = _sync_props(dav_client, overlay_auth, username, slug)
    assert original_token == original_token_before
    assert original_ctag == original_ctag_before
    assert "/o/" not in original_token
    assert "/o/" in overlay_token
    assert overlay_token != overlay_token_before
    assert overlay_ctag != overlay_ctag_before
    assert overlay_ctag != original_ctag


async def test_overlay_expand_hide_is_omitted_not_written_to_raw(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    href = "daily.ics"
    slug = "external-daily"
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            collection = DavCollection(
                user_id=user.id,
                type=CollectionType.CALENDAR,
                slug=slug,
                name="External daily",
                source_type=SourceType.EXTERNAL,
                supported_components=["VEVENT"],
            )
            session.add(collection)
            await session.flush()
            await ResourceService(RuntimeSettings.defaults()).put(
                session,
                collection_id=collection.id,
                href=href,
                raw_data=VEVENT_DAILY,
                meta=WriteMeta(actor_type="external", source="sync"),
            )
            await session.commit()
    finally:
        await engine.dispose()

    url = f"/dav/calendars/{username}/{slug}/{href}"
    hidden = VEVENT_DAILY.replace(
        b"RRULE:FREQ=DAILY;COUNT=3\n",
        b"RRULE:FREQ=DAILY;COUNT=3\nEXDATE:20260902T010000Z\n",
    )
    put = _put(dav_client, dav_auth_header, url, hidden)
    assert put.status_code in {201, 204}

    resource, _versions = await _load(integration_settings, username, href, slug=slug)
    assert resource is not None
    assert "CANCELLED" not in resource.raw_data
    assert "EXDATE" not in resource.raw_data

    query = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
        "<D:prop><C:calendar-data>"
        '<C:expand start="20260901T000000Z" end="20260904T000000Z"/>'
        "</C:calendar-data></D:prop>"
        '<C:filter><C:comp-filter name="VCALENDAR">'
        '<C:comp-filter name="VEVENT">'
        '<C:time-range start="20260901T000000Z" end="20260904T000000Z"/>'
        "</C:comp-filter></C:comp-filter></C:filter>"
        "</C:calendar-query>"
    )
    report = dav_client.request(
        "REPORT",
        f"/dav/calendars/{username}/{slug}/",
        headers={**dav_auth_header, "Content-Type": "application/xml", "Depth": "1"},
        content=query,
    )
    assert report.status_code == 207
    # Overlay hide: omit the instance from expand; do not synthesize CANCELLED.
    assert b"STATUS:CANCELLED" not in report.content
    assert b"20260902T010000Z" not in report.content
    assert b"20260901T010000Z" in report.content
    assert b"20260903T010000Z" in report.content
