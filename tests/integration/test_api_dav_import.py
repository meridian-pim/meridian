"""REST 一次性 CalDAV 导入。"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_PASSWORD = "dav-import-rest-secret-pw"
_USERNAME = "dav-user"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)
_BASE = "https://dav-import.example.test"
_WORK = f"{_BASE}/dav/calendars/alice/work/"
_EVENT_A = f"{_WORK}a.ics"
_EVENT_B = f"{_WORK}b.ics"
_EVENT_WINDOW = {
    "start": "2026-10-01T00:00:00+00:00",
    "end": "2026-10-03T00:00:00+00:00",
}

_ICS_A = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:dav-import-rest-a@test
DTSTART:20261001T090000Z
DTEND:20261001T100000Z
SUMMARY:Import A
END:VEVENT
END:VCALENDAR
"""

_ICS_B = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:dav-import-rest-b@test
DTSTART:20261002T090000Z
DTEND:20261002T100000Z
SUMMARY:Import B
END:VEVENT
END:VCALENDAR
"""


def _assert_no_secrets(payload: object, secret: str) -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key == "password":
                continue
            _assert_no_secrets(value, secret)
        return
    if isinstance(payload, list):
        for item in payload:
            _assert_no_secrets(item, secret)
        return
    if isinstance(payload, str):
        assert secret not in payload


def _multistatus(*responses: str) -> bytes:
    inner = "".join(responses)
    return (
        f'<?xml version="1.0" encoding="utf-8"?><D:multistatus {_NS}>{inner}</D:multistatus>'
    ).encode()


def _response(
    href: str,
    *,
    displayname: str | None = None,
    collection: bool = False,
    calendar: bool = False,
    etag: str | None = None,
    components: str | None = None,
    calendar_data: bytes | None = None,
    sync_token: str | None = None,
) -> str:
    props: list[str] = []
    if displayname is not None:
        props.append(f"<D:displayname>{displayname}</D:displayname>")
    if etag is not None:
        props.append(f"<D:getetag>{etag}</D:getetag>")
    if sync_token is not None:
        props.append(f"<D:sync-token>{sync_token}</D:sync-token>")
    types: list[str] = []
    if collection:
        types.append("<D:collection/>")
    if calendar:
        types.append("<C:calendar/>")
    if types:
        props.append(f"<D:resourcetype>{''.join(types)}</D:resourcetype>")
    else:
        props.append("<D:resourcetype/>")
    if components is not None:
        props.append(
            f"<C:supported-calendar-component-set>{components}</C:supported-calendar-component-set>"
        )
    if calendar_data is not None:
        text = calendar_data.decode("utf-8")
        props.append(f"<C:calendar-data><![CDATA[{text}]]></C:calendar-data>")
    return (
        "<D:response>"
        f"<D:href>{href}</D:href>"
        "<D:propstat><D:prop>"
        f"{''.join(props)}"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
        "</D:response>"
    )


def _calendar_207(href: str, display_name: str) -> bytes:
    return _multistatus(
        _response(
            href,
            displayname=display_name,
            collection=True,
            calendar=True,
            components="VEVENT",
            sync_token="http://example/sync/1",
        )
    )


def _depth1_two_events() -> bytes:
    return _multistatus(
        _response("/dav/calendars/alice/work/", collection=True, calendar=True),
        _response(_EVENT_A, etag='"a"'),
        _response(_EVENT_B, etag='"b"'),
    )


def _multiget_two() -> bytes:
    return _multistatus(
        _response(_EVENT_A, etag='"a"', calendar_data=_ICS_A),
        _response(_EVENT_B, etag='"b"', calendar_data=_ICS_B),
    )


def _mock_remote_calendar(*, start: str = _WORK) -> None:
    respx.route(method="PROPFIND", url=f"{_BASE}/.well-known/caldav").mock(
        return_value=httpx.Response(404)
    )
    respx.route(method="PROPFIND", url=start).mock(
        return_value=httpx.Response(207, content=_calendar_207(start, "Work"))
    )


def _mock_import_listing() -> None:
    def _report(request: httpx.Request) -> httpx.Response:
        if b"calendar-multiget" in request.content:
            return httpx.Response(207, content=_multiget_two())
        return httpx.Response(403)

    respx.route(method="REPORT", url=_WORK).mock(side_effect=_report)
    respx.route(method="PROPFIND", url=_WORK).mock(
        return_value=httpx.Response(207, content=_depth1_two_events())
    )


@respx.mock
def test_discover_success(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    _mock_remote_calendar()
    response = api_client.post(
        "/api/v1/dav-import/discover",
        json={"base_url": _WORK, "username": _USERNAME, "password": _PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    _assert_no_secrets(body, _PASSWORD)
    assert _PASSWORD not in response.text
    assert body["calendars"]
    first = body["calendars"][0]
    assert first["href"] == _WORK
    assert first["display_name"] == "Work"
    assert "VEVENT" in first["components"]


@respx.mock
def test_discover_auth_failure(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    respx.route(method="PROPFIND").mock(return_value=httpx.Response(401))
    response = api_client.post(
        "/api/v1/dav-import/discover",
        json={"base_url": f"{_BASE}/dav/", "username": _USERNAME, "password": _PASSWORD},
        headers=headers,
    )
    assert response.status_code == 502, response.text
    body = response.json()
    _assert_no_secrets(body, _PASSWORD)
    assert _PASSWORD not in response.text
    assert body["error"]["code"] == "external_sync_failed"


@respx.mock
def test_import_into_local_writable(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    calendars = api_client.get("/api/v1/calendars").json()["items"]
    calendar_id = next(item["id"] for item in calendars if item["slug"] == "calendar")
    _mock_import_listing()
    response = api_client.post(
        "/api/v1/dav-import/import",
        json={
            "base_url": _WORK,
            "username": _USERNAME,
            "password": _PASSWORD,
            "remote_href": _WORK,
            "collection_id": calendar_id,
            "on_conflict": "skip",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    _assert_no_secrets(body, _PASSWORD)
    assert _PASSWORD not in response.text
    assert body["collection_id"] == calendar_id
    assert body["created"] == 2
    assert body["failed"] == 0
    assert body["truncated"] is False
    events = api_client.get(
        "/api/v1/events",
        params={**_EVENT_WINDOW, "calendars": str(calendar_id)},
    )
    assert events.status_code == 200, events.text
    titles = {item.get("summary") for item in events.json()["items"]}
    assert "Import A" in titles
    assert "Import B" in titles


@respx.mock
def test_import_rejects_non_writable(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    runtime = RuntimeSettings.defaults()

    async def _seed() -> int:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                ext = await CollectionService().create_with_slug(
                    session,
                    user_id=user_id,
                    collection_type=CollectionType.CALENDAR,
                    slug="external-dav-import",
                    name="External",
                    supported_components=["VEVENT", "VTODO"],
                    source_type=SourceType.EXTERNAL,
                    runtime=runtime,
                )
                return ext.id
        finally:
            await engine.dispose()

    collection_id = asyncio.run(_seed())
    response = api_client.post(
        "/api/v1/dav-import/import",
        json={
            "base_url": _WORK,
            "username": _USERNAME,
            "password": _PASSWORD,
            "remote_href": _WORK,
            "collection_id": collection_id,
            "on_conflict": "skip",
        },
        headers=headers,
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "read_only_collection"
    assert _PASSWORD not in response.text


@respx.mock
def test_import_truncated_when_over_max_resources(
    api_client: TestClient,
    api_account: tuple[str, str],
) -> None:
    from unittest.mock import AsyncMock, patch

    from meridian.domain.app_settings.service import AppSettingsService

    headers = login(api_client, api_account)
    calendars = api_client.get("/api/v1/calendars").json()["items"]
    calendar_id = next(item["id"] for item in calendars if item["slug"] == "calendar")
    base = RuntimeSettings.defaults()
    limited = replace(base, sync=replace(base.sync, max_resources_per_run=1))
    _mock_import_listing()
    with patch.object(AppSettingsService, "get_snapshot", new=AsyncMock(return_value=limited)):
        response = api_client.post(
            "/api/v1/dav-import/import",
            json={
                "base_url": _WORK,
                "username": _USERNAME,
                "password": _PASSWORD,
                "remote_href": _WORK,
                "collection_id": calendar_id,
                "on_conflict": "skip",
            },
            headers=headers,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["truncated"] is True
    assert body["created"] == 1
    assert body["failed"] == 0


@respx.mock
def test_import_create_collection_name(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    _mock_import_listing()
    response = api_client.post(
        "/api/v1/dav-import/import",
        json={
            "base_url": _WORK,
            "username": _USERNAME,
            "password": _PASSWORD,
            "remote_href": _WORK,
            "create_collection_name": "Imported From DAV",
            "on_conflict": "skip",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["truncated"] is False
    collection_id = body["collection_id"]
    calendars = api_client.get("/api/v1/calendars").json()["items"]
    match = next(item for item in calendars if item["id"] == collection_id)
    assert match["name"] == "Imported From DAV"
    assert match["source_type"] == "local"
    assert match["writable"] is True
