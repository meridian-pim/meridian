"""CalDAV REPORT：完整 calendar-query 与 calendar-data（RFC 4791）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.dav.webdav.xml import localname, parse_xml

pytestmark = pytest.mark.dav

_ICS_TYPE = "text/calendar; charset=utf-8"
_XML_TYPE = "application/xml; charset=utf-8"


def _calendar(*components: str) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Meridian//test//EN"]
    lines.extend(components)
    lines.extend(["END:VCALENDAR", ""])
    return "\r\n".join(lines)


def _vevent(
    *,
    uid: str,
    dtstart: str,
    dtend: str,
    summary: str | None = None,
    description: str | None = None,
    location: str | None = None,
    rrule: str | None = None,
    tzid: str | None = None,
    alarm: bool = False,
) -> str:
    title = summary if summary is not None else uid
    start = f"DTSTART;TZID={tzid}:{dtstart}" if tzid else f"DTSTART:{dtstart}"
    end = f"DTEND;TZID={tzid}:{dtend}" if tzid else f"DTEND:{dtend}"
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        start,
        end,
        f"SUMMARY:{title}",
    ]
    if description is not None:
        lines.append(f"DESCRIPTION:{description}")
    if location is not None:
        lines.append(f"LOCATION:{location}")
    if rrule is not None:
        lines.append(f"RRULE:{rrule}")
    if alarm:
        lines.extend(
            [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "DESCRIPTION:Reminder",
                "TRIGGER:-PT10M",
                "END:VALARM",
            ]
        )
    lines.append("END:VEVENT")
    return _calendar(*lines)


def _vtodo(
    *,
    uid: str,
    summary: str | None = None,
    dtstart: str | None = None,
    due: str | None = None,
    completed: str | None = None,
    created: str | None = None,
) -> str:
    title = summary if summary is not None else uid
    lines = ["BEGIN:VTODO", f"UID:{uid}", f"SUMMARY:{title}"]
    if dtstart is not None:
        lines.append(f"DTSTART:{dtstart}")
    if due is not None:
        lines.append(f"DUE:{due}")
    if completed is not None:
        lines.append(f"COMPLETED:{completed}")
    if created is not None:
        lines.append(f"CREATED:{created}")
    lines.append("END:VTODO")
    return _calendar(*lines)


def _put(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    href: str,
    body: str,
) -> int:
    response = client.put(
        f"/dav/calendars/{username}/calendar/{href}",
        headers={**auth, "Content-Type": _ICS_TYPE},
        content=body,
        follow_redirects=False,
    )
    return response.status_code


def _query_xml(
    inner_filter: str,
    *,
    calendar_data: str = "        <C:calendar-data/>\n",
) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
        "  <D:prop>\n"
        "    <D:getetag/>\n"
        f"{calendar_data}"
        "  </D:prop>\n"
        "  <C:filter>\n"
        '    <C:comp-filter name="VCALENDAR">\n'
        f"{inner_filter}"
        "    </C:comp-filter>\n"
        "  </C:filter>\n"
        "</C:calendar-query>\n"
    )


def _vevent_filter(*, extra: str = "", start: str | None = None, end: str | None = None) -> str:
    time_range = ""
    if start is not None or end is not None:
        attrs: list[str] = []
        if start is not None:
            attrs.append(f'start="{start}"')
        if end is not None:
            attrs.append(f'end="{end}"')
        time_range = f"        <C:time-range {' '.join(attrs)}/>\n"
    return f'      <C:comp-filter name="VEVENT">\n{time_range}{extra}      </C:comp-filter>\n'


def _vtodo_filter(*, extra: str = "", start: str | None = None, end: str | None = None) -> str:
    time_range = ""
    if start is not None or end is not None:
        attrs: list[str] = []
        if start is not None:
            attrs.append(f'start="{start}"')
        if end is not None:
            attrs.append(f'end="{end}"')
        time_range = f"        <C:time-range {' '.join(attrs)}/>\n"
    return f'      <C:comp-filter name="VTODO">\n{time_range}{extra}      </C:comp-filter>\n'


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


def _responses(root: etree._Element) -> list[etree._Element]:
    return [child for child in root if localname(child) == "response"]


def _calendar_data(response: etree._Element) -> str:
    for el in response.iter():
        if isinstance(el.tag, str) and localname(el) == "calendar-data":
            return el.text or ""
    return ""


def _joined(root: etree._Element) -> str:
    return "\n".join(_calendar_data(item) for item in _responses(root))


def test_nested_vevent_time_range(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    assert (
        _put(
            dav_client,
            dav_auth_header,
            username,
            "in-range.ics",
            _vevent(
                uid="in-range@meridian.test",
                dtstart="20260801T100000Z",
                dtend="20260801T110000Z",
            ),
        )
        == 201
    )
    assert (
        _put(
            dav_client,
            dav_auth_header,
            username,
            "out-range.ics",
            _vevent(
                uid="out-range@meridian.test",
                dtstart="20260901T100000Z",
                dtend="20260901T110000Z",
            ),
        )
        == 201
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vevent_filter(start="20260801T000000Z", end="20260802T000000Z")),
    )
    data = _joined(root)
    assert "in-range@meridian.test" in data
    assert "out-range@meridian.test" not in data
    assert len(_responses(root)) == 1


def test_recurring_count_outside_window_is_not_returned(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    assert (
        _put(
            dav_client,
            dav_auth_header,
            username,
            "short.ics",
            _vevent(
                uid="short@meridian.test",
                dtstart="20260701T090000Z",
                dtend="20260701T100000Z",
                rrule="FREQ=WEEKLY;COUNT=2",
            ),
        )
        == 201
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vevent_filter(start="20260801T000000Z", end="20260808T000000Z")),
    )
    assert _responses(root) == []


def test_prop_filter_summary_text_match(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "hello.ics",
        _vevent(
            uid="hello@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="hello world",
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "other.ics",
        _vevent(
            uid="other@meridian.test",
            dtstart="20260801T120000Z",
            dtend="20260801T130000Z",
            summary="unrelated",
        ),
    )
    extra = (
        '        <C:prop-filter name="SUMMARY">\n'
        "          <C:text-match>hello</C:text-match>\n"
        "        </C:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=extra)))
    data = _joined(root)
    assert "hello@meridian.test" in data
    assert "other@meridian.test" not in data


def test_text_match_negate_condition(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "hello.ics",
        _vevent(
            uid="hello@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="hello world",
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "other.ics",
        _vevent(
            uid="other@meridian.test",
            dtstart="20260801T120000Z",
            dtend="20260801T130000Z",
            summary="unrelated",
        ),
    )
    extra = (
        '        <C:prop-filter name="SUMMARY">\n'
        '          <C:text-match negate-condition="yes">hello</C:text-match>\n'
        "        </C:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=extra)))
    data = _joined(root)
    assert "hello@meridian.test" not in data
    assert "other@meridian.test" in data


def test_is_not_defined_location(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "with-loc.ics",
        _vevent(
            uid="with-loc@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            location="Office",
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "no-loc.ics",
        _vevent(
            uid="no-loc@meridian.test",
            dtstart="20260801T120000Z",
            dtend="20260801T130000Z",
        ),
    )
    extra = (
        '        <C:prop-filter name="LOCATION">\n'
        "          <C:is-not-defined/>\n"
        "        </C:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=extra)))
    data = _joined(root)
    assert "no-loc@meridian.test" in data
    assert "with-loc@meridian.test" not in data


def test_param_filter_dtstart_tzid(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "zoned.ics",
        _vevent(
            uid="zoned@meridian.test",
            dtstart="20260801T100000",
            dtend="20260801T110000",
            tzid="America/New_York",
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "utc.ics",
        _vevent(
            uid="utc@meridian.test",
            dtstart="20260801T140000Z",
            dtend="20260801T150000Z",
        ),
    )
    extra = (
        '        <C:prop-filter name="DTSTART">\n'
        '          <C:param-filter name="TZID">\n'
        "            <C:text-match>America/New_York</C:text-match>\n"
        "          </C:param-filter>\n"
        "        </C:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=extra)))
    data = _joined(root)
    assert "zoned@meridian.test" in data
    assert "utc@meridian.test" not in data


def test_nested_valarm_comp_filter(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "alarm.ics",
        _vevent(
            uid="alarm@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            alarm=True,
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "plain.ics",
        _vevent(
            uid="plain@meridian.test",
            dtstart="20260801T120000Z",
            dtend="20260801T130000Z",
        ),
    )
    extra = '        <C:comp-filter name="VALARM"/>\n'
    root = _report(dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=extra)))
    data = _joined(root)
    assert "alarm@meridian.test" in data
    assert "plain@meridian.test" not in data


def test_vtodo_time_range_due_completed_and_optional_undated(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    due_status = _put(
        dav_client,
        dav_auth_header,
        username,
        "due.ics",
        _vtodo(uid="due@meridian.test", due="20260801T180000Z"),
    )
    assert due_status in {201, 204}
    _put(
        dav_client,
        dav_auth_header,
        username,
        "due-out.ics",
        _vtodo(uid="due-out@meridian.test", due="20260901T180000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "done.ics",
        _vtodo(
            uid="done@meridian.test",
            dtstart="20250101T100000Z",
            due="20250102T100000Z",
            completed="20260801T120000Z",
        ),
    )
    undated_status = _put(
        dav_client,
        dav_auth_header,
        username,
        "undated.ics",
        _vtodo(uid="undated@meridian.test"),
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vtodo_filter(start="20260801T000000Z", end="20260802T000000Z")),
    )
    data = _joined(root)
    assert "due@meridian.test" in data
    assert "due-out@meridian.test" not in data
    assert "done@meridian.test" in data
    assert undated_status in {201, 204}
    assert "undated@meridian.test" in data


def test_cancelled_override_matches_time_range(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Meridian//test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:cancel@meridian.test\r\n"
        "DTSTART:20260803T090000Z\r\nDTEND:20260803T100000Z\r\n"
        "SUMMARY:weekly\r\nRRULE:FREQ=WEEKLY;COUNT=4\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:cancel@meridian.test\r\n"
        "RECURRENCE-ID:20260817T090000Z\r\n"
        "DTSTART:20260817T090000Z\r\nDTEND:20260817T100000Z\r\n"
        "STATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    assert _put(dav_client, dav_auth_header, username, "cancel.ics", ics) in {201, 204}
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vevent_filter(start="20260817T000000Z", end="20260818T000000Z")),
    )
    assert "cancel@meridian.test" in _joined(root)


def test_calendar_data_expand_instances(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "weekly.ics",
        _vevent(
            uid="weekly@meridian.test",
            dtstart="20260803T090000Z",
            dtend="20260803T100000Z",
            rrule="FREQ=WEEKLY;COUNT=4",
        ),
    )
    calendar_data = (
        "        <C:calendar-data>\n"
        '          <C:expand start="20260803T000000Z" end="20260824T000000Z"/>\n'
        "        </C:calendar-data>\n"
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(
            _vevent_filter(start="20260803T000000Z", end="20260824T000000Z"),
            calendar_data=calendar_data,
        ),
    )
    assert len(_responses(root)) == 1
    data = _calendar_data(_responses(root)[0]).upper()
    assert data.count("BEGIN:VEVENT") >= 2
    assert "RECURRENCE-ID" in data
    assert "RRULE" not in data


def test_calendar_data_partial_keeps_summary_and_uid(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "partial.ics",
        _vevent(
            uid="partial@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="Keep me",
            description="Drop me",
        ),
    )
    calendar_data = (
        "        <C:calendar-data>\n"
        '          <C:comp name="VCALENDAR">\n'
        '            <C:comp name="VEVENT">\n'
        '              <C:prop name="SUMMARY"/>\n'
        "            </C:comp>\n"
        "          </C:comp>\n"
        "        </C:calendar-data>\n"
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vevent_filter(), calendar_data=calendar_data),
    )
    assert len(_responses(root)) == 1
    data = _calendar_data(_responses(root)[0]).upper()
    assert "SUMMARY" in data
    assert "PARTIAL@MERIDIAN.TEST" in data
    assert "DESCRIPTION" not in data
    assert "DROP ME" not in data


def test_limit_recurrence_set_does_not_500(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "limit.ics",
        _vevent(
            uid="limit@meridian.test",
            dtstart="20260803T090000Z",
            dtend="20260803T100000Z",
            rrule="FREQ=WEEKLY;COUNT=8",
        ),
    )
    calendar_data = (
        "        <C:calendar-data>\n"
        '          <C:limit-recurrence-set start="20260801T000000Z"'
        ' end="20260831T000000Z"/>\n'
        "        </C:calendar-data>\n"
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(
            _vevent_filter(start="20260801T000000Z", end="20260831T000000Z"),
            calendar_data=calendar_data,
        ),
    )
    assert len(_responses(root)) == 1
    assert "limit@meridian.test" in _calendar_data(_responses(root)[0])


def test_text_match_octet_collation_is_case_sensitive(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "case.ics",
        _vevent(
            uid="case@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="Hello",
        ),
    )
    folded = (
        '        <C:prop-filter name="SUMMARY">\n'
        '          <C:text-match collation="i;unicode-casemap">hello</C:text-match>\n'
        "        </C:prop-filter>\n"
    )
    octet = (
        '        <C:prop-filter name="SUMMARY">\n'
        '          <C:text-match collation="i;octet">hello</C:text-match>\n'
        "        </C:prop-filter>\n"
    )
    folded_root = _report(
        dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=folded))
    )
    assert "case@meridian.test" in _joined(folded_root)
    octet_root = _report(
        dav_client, dav_auth_header, username, _query_xml(_vevent_filter(extra=octet))
    )
    assert _responses(octet_root) == []


def test_limit_freebusy_set_clips_freebusy_periods(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    body = _calendar(
        "BEGIN:VEVENT",
        "UID:fb@meridian.test",
        "DTSTART:20260801T100000Z",
        "DTEND:20260801T110000Z",
        "SUMMARY:with freebusy",
        "END:VEVENT",
        "BEGIN:VFREEBUSY",
        "UID:fb-comp@meridian.test",
        "FREEBUSY:20260801T000000Z/20260802T000000Z,20260901T000000Z/20260902T000000Z",
        "END:VFREEBUSY",
    )
    assert _put(dav_client, dav_auth_header, username, "freebusy.ics", body) == 201
    calendar_data = (
        "        <C:calendar-data>\n"
        '          <C:limit-freebusy-set start="20260801T000000Z"'
        ' end="20260815T000000Z"/>\n'
        "        </C:calendar-data>\n"
    )
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _query_xml(_vevent_filter(), calendar_data=calendar_data),
    )
    assert len(_responses(root)) == 1
    data = _calendar_data(_responses(root)[0])
    assert "20260801T000000Z/20260802T000000Z" in data
    assert "20260901T000000Z" not in data
