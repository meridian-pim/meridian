"""CalDAV REPORT：calendar-multiget / calendar-query。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.dav.webdav.xml import NS_DAV, localname, parse_xml, qn

pytestmark = pytest.mark.dav

_ICS_TYPE = "text/calendar; charset=utf-8"
_XML_TYPE = "application/xml; charset=utf-8"


def _vevent(*, uid: str, dtstart: str, dtend: str, rrule: str | None = None) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Meridian//test//EN",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTART:{dtstart}",
        f"DTEND:{dtend}",
        f"SUMMARY:{uid}",
    ]
    if rrule is not None:
        lines.append(f"RRULE:{rrule}")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return "\r\n".join(lines)


def _vtodo(*, uid: str, dtstart: str, due: str) -> str:
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Meridian//test//EN",
            "BEGIN:VTODO",
            f"UID:{uid}",
            f"DTSTART:{dtstart}",
            f"DUE:{due}",
            f"SUMMARY:{uid}",
            "END:VTODO",
            "END:VCALENDAR",
            "",
        ]
    )


def _put(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    href: str,
    body: str,
) -> None:
    response = client.put(
        f"/dav/calendars/{username}/calendar/{href}",
        headers={**auth, "Content-Type": _ICS_TYPE},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code in {201, 204}


def _report(client: TestClient, auth: dict[str, str], username: str, body: str) -> etree._Element:
    response = client.request(
        "REPORT",
        f"/dav/calendars/{username}/calendar/",
        headers={**auth, "Content-Type": _XML_TYPE, "Depth": "1"},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code == 207
    return parse_xml(response.content)


def _multiget_xml(username: str, hrefs: list[str]) -> str:
    href_els = "\n".join(
        f"  <D:href>/dav/calendars/{username}/calendar/{name}</D:href>" for name in hrefs
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<C:calendar-multiget xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
        "  <D:prop><D:getetag/><C:calendar-data/></D:prop>\n"
        f"{href_els}\n"
        "</C:calendar-multiget>\n"
    )


def _query_xml(*, component: str, start: str | None = None, end: str | None = None) -> str:
    time_range = ""
    if start is not None or end is not None:
        attrs: list[str] = []
        if start is not None:
            attrs.append(f'start="{start}"')
        if end is not None:
            attrs.append(f'end="{end}"')
        time_range = f"        <C:time-range {' '.join(attrs)}/>\n"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
        "  <D:prop><D:getetag/><C:calendar-data/></D:prop>\n"
        "  <C:filter>\n"
        '    <C:comp-filter name="VCALENDAR">\n'
        f'      <C:comp-filter name="{component}">\n'
        f"{time_range}"
        "      </C:comp-filter>\n"
        "    </C:comp-filter>\n"
        "  </C:filter>\n"
        "</C:calendar-query>\n"
    )


def _responses(root: etree._Element) -> list[etree._Element]:
    return [child for child in root if localname(child) == "response"]


def _href(response: etree._Element) -> str:
    el = response.find(qn(NS_DAV, "href"))
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _status_codes(response: etree._Element) -> list[int]:
    codes: list[int] = []
    for el in response.iter(qn(NS_DAV, "status")):
        parts = (el.text or "").split()
        if len(parts) >= 2 and parts[1].isdigit():
            codes.append(int(parts[1]))
    return codes


def _calendar_data(response: etree._Element) -> str:
    for el in response.iter():
        if isinstance(el.tag, str) and localname(el) == "calendar-data":
            return el.text or ""
    return ""


def test_calendar_multiget_returns_two_events(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "a.ics",
        _vevent(uid="uid-a@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "b.ics",
        _vevent(uid="uid-b@meridian.test", dtstart="20260901T100000Z", dtend="20260901T110000Z"),
    )
    root = _report(
        dav_client, dav_auth_header, username, _multiget_xml(username, ["a.ics", "b.ics"])
    )
    responses = _responses(root)
    assert len(responses) == 2
    bodies = []
    for item in responses:
        assert 200 in _status_codes(item)
        bodies.append(_calendar_data(item))
    joined = "\n".join(bodies)
    assert "uid-a@meridian.test" in joined
    assert "uid-b@meridian.test" in joined


def test_calendar_multiget_missing_href_is_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "a.ics",
        _vevent(uid="uid-a@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _multiget_xml(username, ["a.ics", "missing.ics"]),
    )
    by_href = {_href(item): item for item in _responses(root)}
    missing = by_href.get(f"/dav/calendars/{username}/calendar/missing.ics")
    assert missing is not None
    assert 404 in _status_codes(missing)


def test_calendar_query_timerange_returns_one_event(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "in-range.ics",
        _vevent(uid="in-range@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "out-range.ics",
        _vevent(
            uid="out-range@meridian.test", dtstart="20260901T100000Z", dtend="20260901T110000Z"
        ),
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(component="VEVENT", start="20260801T000000Z", end="20260802T000000Z"),
    )
    responses = _responses(root)
    assert len(responses) == 1
    assert 200 in _status_codes(responses[0])
    data = _calendar_data(responses[0])
    assert "in-range@meridian.test" in data
    assert "out-range@meridian.test" not in data


def test_calendar_query_recurring_weekly_master_before_window_is_returned(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    """Phase 1 does not expand recurrences.

    A weekly event whose master DTSTART is before the query window but whose
    COUNT still produces instances inside the window is returned as a whole
    resource. Overlap is the master span or a coarse RRULE until bound;
    Phase 2 will expand occurrences.
    """
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "weekly.ics",
        _vevent(
            uid="weekly@meridian.test",
            dtstart="20260701T090000Z",
            dtend="20260701T100000Z",
            rrule="FREQ=WEEKLY;COUNT=10",
        ),
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(component="VEVENT", start="20260801T000000Z", end="20260808T000000Z"),
    )
    responses = _responses(root)
    assert len(responses) == 1
    assert 200 in _status_codes(responses[0])
    assert "weekly@meridian.test" in _calendar_data(responses[0])


def test_empty_sync_collection_is_400(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.request(
        "REPORT",
        f"/dav/calendars/{username}/calendar/",
        headers={**dav_auth_header, "Content-Type": _XML_TYPE, "Depth": "1"},
        content='<?xml version="1.0" encoding="utf-8"?><D:sync-collection xmlns:D="DAV:"/>',
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_unsupported_report_is_403(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.request(
        "REPORT",
        f"/dav/calendars/{username}/calendar/",
        headers={**dav_auth_header, "Content-Type": _XML_TYPE, "Depth": "1"},
        content=(
            '<?xml version="1.0" encoding="utf-8"?>'
            '<C:free-busy-query xmlns:C="urn:ietf:params:xml:ns:caldav"/>'
        ),
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert b"supported-report" in response.content


def test_calendar_query_vtodo_filter_excludes_vevent(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "event.ics",
        _vevent(uid="event@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "task.ics",
        _vtodo(uid="task@meridian.test", dtstart="20260801T090000Z", due="20260801T180000Z"),
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(component="VTODO"))
    responses = _responses(root)
    assert len(responses) == 1
    data = _calendar_data(responses[0])
    assert "task@meridian.test" in data
    assert "event@meridian.test" not in data
