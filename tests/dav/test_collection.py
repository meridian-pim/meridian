"""Calendar collection PROPFIND / PROPPATCH / MKCALENDAR / DELETE."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "C": "urn:ietf:params:xml:ns:caldav",
    "A": "http://apple.com/ns/ical/",
    "CS": "http://calendarserver.org/ns/",
}

_PROPFIND_COLLECTION = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
    b' xmlns:A="http://apple.com/ns/ical/" xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop>"
    b"<D:displayname/>"
    b"<D:resourcetype/>"
    b"<CS:getctag/>"
    b"<D:sync-token/>"
    b"<A:calendar-color/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPPATCH_NAME_COLOR = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:A="http://apple.com/ns/ical/">'
    b"<D:set><D:prop>"
    b"<D:displayname>Painted</D:displayname>"
    b"<A:calendar-color>#FF00AA</A:calendar-color>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_PROPPATCH_PROTECTED = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:set><D:prop>"
    b"<CS:getctag>999</CS:getctag>"
    b"<D:displayname>Hacked</D:displayname>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_MKCALENDAR_DISPLAYNAME = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<C:mkcalendar xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:set><D:prop>"
    b"<D:displayname>Office</D:displayname>"
    b"</D:prop></D:set>"
    b"</C:mkcalendar>"
)


def _url(username: str, slug: str = "calendar") -> str:
    return f"/dav/calendars/{username}/{slug}/"


def _dav(
    client: TestClient,
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None = None,
    *,
    depth: str | None = None,
) -> Any:
    hdrs = dict(headers)
    if depth is not None:
        hdrs["Depth"] = depth
    if body is not None:
        hdrs["Content-Type"] = "application/xml"
    return client.request(
        method,
        url,
        headers=hdrs,
        content=body,
        follow_redirects=False,
    )


def _tree(response: Any) -> etree._Element:
    return etree.fromstring(response.content)


def _text(el: etree._Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text


def _response_hrefs(tree: etree._Element) -> list[str]:
    return [_text(el) for el in tree.findall("D:response/D:href", NS)]


def test_propfind_default_calendar_depth_0(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPFIND", url, dav_auth_header, depth="0")
    assert response.status_code == 207
    tree = _tree(response)
    assert _text(tree.find(".//D:displayname", NS)) == "Calendar"
    assert tree.find(".//D:resourcetype/C:calendar", NS) is not None
    assert tree.find(".//CS:getctag", NS) is not None
    token = _text(tree.find(".//D:sync-token", NS))
    assert token.startswith("http://meridian.local/ns/sync/")


def test_proppatch_displayname_and_calendar_color(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    patched = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_NAME_COLOR)
    assert patched.status_code == 207

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    tree = _tree(found)
    assert _text(tree.find(".//D:displayname", NS)) == "Painted"
    assert _text(tree.find(".//A:calendar-color", NS)) == "#FF00AA"


def test_proppatch_getctag_forbidden_leaves_displayname(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_PROTECTED)
    assert response.status_code == 403
    assert b"cannot-modify-protected-property" in response.content

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    assert _text(_tree(found).find(".//D:displayname", NS)) == "Calendar"


def test_mkcalendar_empty_body_then_conflict(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, "work")
    created = _dav(dav_client, "MKCALENDAR", url, dav_auth_header)
    assert created.status_code == 201
    assert created.headers["location"] == url

    again = _dav(dav_client, "MKCALENDAR", url, dav_auth_header)
    assert again.status_code == 405


def test_mkcalendar_xml_sets_displayname(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, "office")
    created = _dav(dav_client, "MKCALENDAR", url, dav_auth_header, _MKCALENDAR_DISPLAYNAME)
    assert created.status_code == 201

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    assert _text(_tree(found).find(".//D:displayname", NS)) == "Office"


def test_propfind_depth_1_empty_collection_only_self(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, "empty")
    created = _dav(dav_client, "MKCALENDAR", url, dav_auth_header)
    assert created.status_code == 201

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="1")
    assert found.status_code == 207
    assert _response_hrefs(_tree(found)) == [url]


def test_delete_collection_then_propfind_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, "gone")
    created = _dav(dav_client, "MKCALENDAR", url, dav_auth_header)
    assert created.status_code == 201

    deleted = _dav(dav_client, "DELETE", url, dav_auth_header)
    assert deleted.status_code == 204

    missing = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert missing.status_code == 404


_PROPFIND_TIMEZONE = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:prop><C:calendar-timezone/></D:prop>"
    b"</D:propfind>"
)

_TZ = (
    "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VTIMEZONE\nTZID:Asia/Shanghai\n"
    "BEGIN:STANDARD\nTZOFFSETFROM:+0800\nTZOFFSETTO:+0800\n"
    "DTSTART:19700101T000000\nTZNAME:CST\nEND:STANDARD\n"
    "END:VTIMEZONE\nEND:VCALENDAR"
)

_PROPPATCH_TIMEZONE = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:set><D:prop><C:calendar-timezone>"
    + _TZ.encode()
    + b"</C:calendar-timezone></D:prop></D:set>"
    b"</D:propertyupdate>"
)


def test_proppatch_calendar_timezone_roundtrip(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    patched = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_TIMEZONE)
    assert patched.status_code == 207

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_TIMEZONE, depth="0")
    assert found.status_code == 207
    timezone = _text(_tree(found).find(".//C:calendar-timezone", NS))
    assert "TZID:Asia/Shanghai" in timezone
    assert "BEGIN:VTIMEZONE" in timezone
