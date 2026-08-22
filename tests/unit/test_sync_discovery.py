"""远端 CalDAV 日历发现。"""

from __future__ import annotations

import httpx
import pytest
import respx

from meridian.sync.client import CalDavClient, DavAuthError
from meridian.sync.discovery import discover_calendars

pytestmark = pytest.mark.unit

_BASE = "https://cal.example.test"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)
_DAV_ROOT = f"{_BASE}/dav/"
_PRINCIPAL = f"{_BASE}/dav/principals/alice/"
_HOME = f"{_BASE}/dav/calendars/alice/"
_WORK = f"{_BASE}/dav/calendars/alice/work/"
_PERSONAL = f"{_BASE}/dav/calendars/alice/personal/"
_WELL_KNOWN = f"{_BASE}/.well-known/caldav"


def _client() -> CalDavClient:
    return CalDavClient(base_url=_BASE, timeout_seconds=1.0, max_retries=0)


def _multistatus(*responses: str) -> bytes:
    inner = "".join(responses)
    return f'<?xml version="1.0" encoding="utf-8"?><D:multistatus {_NS}>{inner}</D:multistatus>'.encode()


def _response(
    href: str,
    *,
    displayname: str | None = None,
    collection: bool = True,
    calendar: bool = False,
    principal: str | None = None,
    home: str | None = None,
    ctag: str | None = None,
    sync_token: str | None = None,
    components: str | None = None,
    reports: str | None = None,
) -> str:
    props: list[str] = []
    if displayname is not None:
        props.append(f"<D:displayname>{displayname}</D:displayname>")
    if ctag is not None:
        props.append(f"<CS:getctag>{ctag}</CS:getctag>")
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
    # 文本节点让 PropValue.text 带上 href 路径（解析器遇到纯子元素会把 text 置空）。
    if principal is not None:
        props.append(f"<D:current-user-principal>{principal}</D:current-user-principal>")
    if home is not None:
        props.append(f"<C:calendar-home-set>{home}</C:calendar-home-set>")
    if components is not None:
        props.append(
            f"<C:supported-calendar-component-set>{components}</C:supported-calendar-component-set>"
        )
    if reports is not None:
        props.append(f"<D:supported-report-set>{reports}</D:supported-report-set>")
    return (
        "<D:response>"
        f"<D:href>{href}</D:href>"
        "<D:propstat><D:prop>"
        f"{''.join(props)}"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
        "</D:response>"
    )


_DAV_ROOT_207 = _multistatus(
    _response("/dav/", principal="/dav/principals/alice/", collection=True)
)
_PRINCIPAL_207 = _multistatus(
    _response("/dav/principals/alice/", home="/dav/calendars/alice/", collection=True)
)
_HOME_DEPTH0_207 = _multistatus(
    _response(
        "/dav/calendars/alice/", displayname="Home", collection=True, home="/dav/calendars/alice/"
    )
)
_HOME_DEPTH1_207 = _multistatus(
    _response("/dav/calendars/alice/", displayname="Home", collection=True),
    _response(
        "/dav/calendars/alice/work/",
        displayname="Work",
        collection=True,
        calendar=True,
        ctag="10",
        sync_token="http://cal.example.test/ns/sync/work",
        components="VEVENT VTODO",
        reports="sync-collection",
    ),
    _response(
        "/dav/calendars/alice/personal/",
        displayname="Personal",
        collection=True,
        calendar=True,
        ctag="11",
        sync_token="http://cal.example.test/ns/sync/personal",
    ),
)
_WORK_CALENDAR_207 = _multistatus(
    _response(
        "/dav/calendars/alice/work/",
        displayname="Work",
        collection=True,
        calendar=True,
        ctag="42",
        sync_token="http://cal.example.test/ns/sync/work",
        reports="sync-collection",
    )
)


@respx.mock
async def test_well_known_redirect_then_principal_home_two_calendars() -> None:
    respx.route(method="PROPFIND", url=_WELL_KNOWN).mock(
        return_value=httpx.Response(301, headers={"Location": "/dav/"})
    )
    respx.route(method="PROPFIND", url=_DAV_ROOT).mock(
        return_value=httpx.Response(207, content=_DAV_ROOT_207)
    )
    respx.route(method="PROPFIND", url=_PRINCIPAL).mock(
        return_value=httpx.Response(207, content=_PRINCIPAL_207)
    )
    respx.route(method="PROPFIND", url=_HOME).mock(
        return_value=httpx.Response(207, content=_HOME_DEPTH1_207)
    )

    async with _client() as client:
        calendars = await discover_calendars(client, f"{_BASE}/")

    assert [item.display_name for item in calendars] == ["Work", "Personal"]
    assert calendars[0].href == _WORK
    assert calendars[1].href == _PERSONAL
    assert calendars[0].ctag == "10"
    assert calendars[0].sync_token == "http://cal.example.test/ns/sync/work"
    assert calendars[0].supports_sync_collection is True
    assert calendars[0].components == ("VEVENT", "VTODO")
    assert calendars[1].supports_sync_collection is True
    assert calendars[1].components == ("VEVENT", "VTODO")


@respx.mock
async def test_missing_well_known_start_url_is_calendar() -> None:
    respx.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))
    respx.route(method="PROPFIND", url=_WORK).mock(
        return_value=httpx.Response(207, content=_WORK_CALENDAR_207)
    )

    async with _client() as client:
        calendars = await discover_calendars(client, _WORK)

    assert len(calendars) == 1
    calendar = calendars[0]
    assert calendar.href == _WORK
    assert calendar.display_name == "Work"
    assert calendar.ctag == "42"
    assert calendar.supports_sync_collection is True
    assert calendar.components == ("VEVENT", "VTODO")


@respx.mock
async def test_start_url_is_calendar_home_lists_children() -> None:
    respx.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))

    def _home_handler(request: httpx.Request) -> httpx.Response:
        depth = request.headers.get("depth", "0")
        if depth == "1":
            return httpx.Response(207, content=_HOME_DEPTH1_207)
        return httpx.Response(207, content=_HOME_DEPTH0_207)

    respx.route(method="PROPFIND", url=_HOME).mock(side_effect=_home_handler)

    async with _client() as client:
        calendars = await discover_calendars(client, _HOME)

    assert [item.display_name for item in calendars] == ["Work", "Personal"]
    assert calendars[0].href == _WORK
    assert calendars[1].href == _PERSONAL


@respx.mock
async def test_401_on_principal_raises_dav_auth_error() -> None:
    respx.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))
    respx.route(method="PROPFIND", url=_DAV_ROOT).mock(
        return_value=httpx.Response(207, content=_DAV_ROOT_207)
    )
    respx.route(method="PROPFIND", url=_PRINCIPAL).mock(
        return_value=httpx.Response(401, headers={"WWW-Authenticate": 'Basic realm="CalDAV"'})
    )

    async with _client() as client:
        with pytest.raises(DavAuthError) as caught:
            await discover_calendars(client, _DAV_ROOT)

    assert caught.value.detail.get("status_code") == 401
    assert "s3cret" not in str(caught.value)
