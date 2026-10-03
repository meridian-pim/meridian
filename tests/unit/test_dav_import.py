"""单元：dav-import 发现与列举/拉取辅助。"""

from __future__ import annotations

import httpx
import pytest
import respx

from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.dav_import.fetch import fetch_calendar_bodies, list_calendar_members
from meridian.domain.dav_import.service import DavImportService
from meridian.sync.client import CalDavClient, DavAuthError

pytestmark = pytest.mark.unit

_BASE = "https://cal.example.test"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)
_WORK = f"{_BASE}/dav/calendars/alice/work/"
_EVENT_A = f"{_WORK}a.ics"
_EVENT_B = f"{_WORK}b.ics"
_PASSWORD = "unit-dav-import-secret"


def _client() -> CalDavClient:
    return CalDavClient(base_url=_BASE, timeout_seconds=1.0, max_retries=0)


def _multistatus(*responses: str, sync_token: str | None = None) -> bytes:
    inner = "".join(responses)
    token = f"<D:sync-token>{sync_token}</D:sync-token>" if sync_token else ""
    return (
        f'<?xml version="1.0" encoding="utf-8"?><D:multistatus {_NS}>{inner}{token}</D:multistatus>'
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
) -> str:
    props: list[str] = []
    if displayname is not None:
        props.append(f"<D:displayname>{displayname}</D:displayname>")
    if etag is not None:
        props.append(f"<D:getetag>{etag}</D:getetag>")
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


_ICS_A = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:dav-import-a@test
DTSTART:20261001T090000Z
DTEND:20261001T100000Z
SUMMARY:A
END:VEVENT
END:VCALENDAR
"""

_ICS_B = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:dav-import-b@test
DTSTART:20261002T090000Z
DTEND:20261002T100000Z
SUMMARY:B
END:VEVENT
END:VCALENDAR
"""


@respx.mock
@pytest.mark.asyncio
async def test_discover_auth_failure() -> None:
    respx.route(method="PROPFIND").mock(return_value=httpx.Response(401))
    service = DavImportService(RuntimeSettings.defaults())
    with pytest.raises(DavAuthError):
        await service.discover(
            base_url=f"{_BASE}/dav/",
            username="alice",
            password=_PASSWORD,
        )


@respx.mock
@pytest.mark.asyncio
async def test_discover_lists_calendars() -> None:
    calendar_207 = _multistatus(
        _response(
            "/dav/calendars/alice/work/",
            displayname="Work",
            collection=True,
            calendar=True,
            components="VEVENT VTODO",
        )
    )
    respx.route(method="PROPFIND", url=f"{_BASE}/.well-known/caldav").mock(
        return_value=httpx.Response(404)
    )
    respx.route(method="PROPFIND", url=_WORK).mock(
        return_value=httpx.Response(207, content=calendar_207)
    )
    service = DavImportService(RuntimeSettings.defaults())
    calendars = await service.discover(base_url=_WORK, username="alice", password=_PASSWORD)
    assert len(calendars) == 1
    assert calendars[0].display_name == "Work"
    assert "VEVENT" in calendars[0].components


@respx.mock
@pytest.mark.asyncio
async def test_list_members_propfind_fallback() -> None:
    # sync-collection 失败 → PROPFIND Depth:1
    respx.route(method="REPORT", url=_WORK).mock(return_value=httpx.Response(403))
    depth1 = _multistatus(
        _response("/dav/calendars/alice/work/", collection=True, calendar=True),
        _response(_EVENT_A, etag='"a"'),
        _response(_EVENT_B, etag='"b"'),
    )
    respx.route(method="PROPFIND", url=_WORK).mock(return_value=httpx.Response(207, content=depth1))
    async with _client() as client:
        members = await list_calendar_members(client, _WORK)
    assert {m.href for m in members} == {_EVENT_A, _EVENT_B}


@respx.mock
@pytest.mark.asyncio
async def test_fetch_bodies_multiget() -> None:
    multiget = _multistatus(
        _response(_EVENT_A, etag='"a"', calendar_data=_ICS_A),
        _response(_EVENT_B, etag='"b"', calendar_data=_ICS_B),
    )
    respx.route(method="REPORT", url=_WORK).mock(return_value=httpx.Response(207, content=multiget))
    async with _client() as client:
        bodies = await fetch_calendar_bodies(client, _WORK, [_EVENT_A, _EVENT_B], batch_size=50)
    assert bodies[_EVENT_A] == _ICS_A
    assert bodies[_EVENT_B] == _ICS_B
