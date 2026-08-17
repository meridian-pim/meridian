"""Full DAV vs Compat DAV (Phase 2.7)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.dav.compat.profiles import match_profile

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "C": "urn:ietf:params:xml:ns:caldav",
    "CARD": "urn:ietf:params:xml:ns:carddav",
    "CS": "http://calendarserver.org/ns/",
}

_APPLE_UA = "iOS/18.5 (22F76) dataaccessd/1.0"
_LEGACY_UA = "Microsoft Office/16.0 (Windows NT 10.0; Microsoft Outlook 16.0.14326; Pro)"
_ANDROID_UA = "DAVx5/4.4.9-ose Android/14"

_PROPFIND_PRINCIPAL = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:prop><C:calendar-home-set/></D:prop>"
    b"</D:propfind>"
)

_PROPFIND_CALENDAR_DATA = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:prop><C:calendar-data/><D:getetag/></D:prop>"
    b"</D:propfind>"
)

_PROPFIND_REPORTS = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:">'
    b"<D:prop><D:supported-report-set/></D:prop>"
    b"</D:propfind>"
)

_PROPFIND_TIMEZONE = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
    b' xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop><C:calendar-timezone/><CS:getctag/></D:prop>"
    b"</D:propfind>"
)

_TZ = (
    "BEGIN:VCALENDAR\n"
    "VERSION:2.0\n"
    "BEGIN:VTIMEZONE\n"
    "TZID:Asia/Shanghai\n"
    "BEGIN:STANDARD\n"
    "TZOFFSETFROM:+0800\n"
    "TZOFFSETTO:+0800\n"
    "DTSTART:19700101T000000\n"
    "TZNAME:CST\n"
    "END:STANDARD\n"
    "END:VTIMEZONE\n"
    "END:VCALENDAR"
)

_PROPPATCH_TIMEZONE = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:set><D:prop>"
    b"<C:calendar-timezone>" + _TZ.encode() + b"</C:calendar-timezone>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

HREF = "apple-event.ics"


def _dav_url(username: str, href: str = HREF) -> str:
    return f"/dav/calendars/{username}/calendar/{href}"


def _compat_url(username: str, href: str = HREF) -> str:
    return f"/compat/calendars/{username}/calendar/{href}"


def _collection_url(username: str, *, root: str = "/dav") -> str:
    return f"{root}/calendars/{username}/calendar/"


def _put(
    client: TestClient,
    url: str,
    auth: dict[str, str],
    body: bytes,
    *,
    user_agent: str | None = None,
) -> Any:
    headers = {**auth, "Content-Type": "text/calendar"}
    if user_agent is not None:
        headers["User-Agent"] = user_agent
    return client.put(url, content=body, headers=headers)


def _get(
    client: TestClient,
    url: str,
    auth: dict[str, str],
    *,
    user_agent: str | None = None,
) -> Any:
    headers = dict(auth)
    if user_agent is not None:
        headers["User-Agent"] = user_agent
    return client.get(url, headers=headers)


def _propfind(
    client: TestClient,
    url: str,
    headers: dict[str, str],
    body: bytes,
    *,
    depth: str = "0",
) -> Any:
    return client.request(
        "PROPFIND",
        url,
        headers={**headers, "Depth": depth, "Content-Type": "application/xml"},
        content=body,
        follow_redirects=False,
    )


def _tree(response: Any) -> etree._Element:
    return etree.fromstring(response.content)


def _text(el: etree._Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text


def _x_prop_names(text: str) -> set[str]:
    names: set[str] = set()
    for line in text.splitlines():
        if line.startswith("X-"):
            names.add(line.split(":", 1)[0].split(";", 1)[0])
    return names


def _drop_lines(raw: bytes, prefixes: tuple[bytes, ...]) -> bytes:
    kept: list[bytes] = []
    for line in raw.splitlines():
        upper = line.upper()
        if any(upper.startswith(prefix) for prefix in prefixes):
            continue
        kept.append(line)
    return b"\n".join(kept) + b"\n"


@pytest.mark.parametrize(
    ("user_agent", "profile"),
    [
        (None, "default"),
        ("curl/8.0", "default"),
        ("iOS/18.5 (22F76) dataaccessd/1.0", "apple"),
        ("Mac OS X/15.5 (24F74) CalendarAgent/929.3", "apple"),
        ("iCal/8.0 (1844)", "apple"),
        ("Calendar/9.0 CFNetwork/1490.0.4 Darwin/23.6.0", "apple"),
        ("KOrganizer/6.0", "korganizer"),
        ("Mozilla/5.0 (X11; Linux x86_64) KDE/6.0", "korganizer"),
        ("DAVx5/4.4.9-ose Android/14", "android_generic"),
        ("DAVdroid/4.2.6", "android_generic"),
        ("OpenCalendar/1.0", "android_generic"),
        (
            "Microsoft Office/16.0 (Windows NT 10.0; Microsoft Outlook 16.0.14326; Pro)",
            "legacy",
        ),
        ("Windows-CE/6.0", "legacy"),
        ("CFNetwork/1490 Darwin/23.6.0", "default"),
    ],
)
def test_match_profile(user_agent: str | None, profile: str) -> None:
    assert match_profile(user_agent) == profile


def test_compat_principal_home_set_stays_under_compat(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = _propfind(
        dav_client,
        f"/compat/principals/{username}/",
        dav_auth_header,
        _PROPFIND_PRINCIPAL,
    )
    assert response.status_code == 207
    href = _tree(response).find(".//C:calendar-home-set/D:href", NS)
    assert _text(href) == f"/compat/calendars/{username}/"
    assert "/dav/" not in _text(href)


def test_compat_put_does_not_strip_hidden_fields(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    stripped = _drop_lines(original, (b"CATEGORIES", b"X-"))
    assert b"CATEGORIES" not in stripped
    assert b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" not in stripped
    updated = _put(
        dav_client,
        _compat_url(username),
        dav_auth_header,
        stripped,
        user_agent=_ANDROID_UA,
    )
    assert updated.status_code == 204

    full = _get(dav_client, _dav_url(username), dav_auth_header)
    assert full.status_code == 200
    assert "CATEGORIES" in full.text
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in full.text


def test_compat_twenty_roundtrips_keep_categories_and_x_props(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    hidden = _x_prop_names(original.decode("utf-8"))
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    for _ in range(20):
        projected = _get(dav_client, _compat_url(username), dav_auth_header, user_agent=_ANDROID_UA)
        assert projected.status_code == 200
        assert "CATEGORIES" not in projected.text
        assert "VALARM" in projected.text
        echoed = _put(
            dav_client,
            _compat_url(username),
            dav_auth_header,
            projected.content,
            user_agent=_ANDROID_UA,
        )
        assert echoed.status_code == 204

    full = _get(dav_client, _dav_url(username), dav_auth_header)
    assert full.status_code == 200
    assert "CATEGORIES:STUDY,AMC10,MATH" in full.text.replace("\r\n", "\n")
    assert _x_prop_names(full.text) >= hidden


def test_full_put_missing_categories_is_real_delete(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    missing = _drop_lines(original, (b"CATEGORIES",))
    updated = _put(dav_client, _dav_url(username), dav_auth_header, missing)
    assert updated.status_code == 204

    full = _get(dav_client, _dav_url(username), dav_auth_header)
    assert full.status_code == 200
    assert "CATEGORIES" not in full.text
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in full.text


def test_profile_does_not_change_stored_etag(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    stripped = _drop_lines(original, (b"CATEGORIES", b"X-"))
    apple = _put(
        dav_client,
        _compat_url(username),
        dav_auth_header,
        stripped,
        user_agent=_APPLE_UA,
    )
    assert apple.status_code == 204
    etag_apple = apple.headers["etag"]

    legacy = _put(
        dav_client,
        _compat_url(username),
        dav_auth_header,
        stripped,
        user_agent=_LEGACY_UA,
    )
    assert legacy.status_code == 204
    assert legacy.headers["etag"] == etag_apple

    dav_get = _get(dav_client, _dav_url(username), dav_auth_header)
    compat_get = _get(dav_client, _compat_url(username), dav_auth_header, user_agent=_APPLE_UA)
    assert dav_get.headers["etag"] == compat_get.headers["etag"] == etag_apple
    assert int(compat_get.headers["content-length"]) == len(compat_get.content)
    assert compat_get.content != dav_get.content


def test_calendar_timezone_proppatch_propfind_roundtrip(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _collection_url(username)

    before = _propfind(dav_client, url, dav_auth_header, _PROPFIND_TIMEZONE)
    assert before.status_code == 207
    before_tree = _tree(before)
    assert before_tree.find(".//C:calendar-timezone", NS) is None or not _text(
        before_tree.find(".//C:calendar-timezone", NS)
    )
    ctag = _text(before_tree.find(".//CS:getctag", NS))

    patched = dav_client.request(
        "PROPPATCH",
        url,
        headers={**dav_auth_header, "Content-Type": "application/xml"},
        content=_PROPPATCH_TIMEZONE,
        follow_redirects=False,
    )
    assert patched.status_code == 207

    found = _propfind(dav_client, url, dav_auth_header, _PROPFIND_TIMEZONE)
    assert found.status_code == 207
    found_tree = _tree(found)
    timezone = _text(found_tree.find(".//C:calendar-timezone", NS))
    assert "BEGIN:VTIMEZONE" in timezone
    assert "TZID:Asia/Shanghai" in timezone
    assert _text(found_tree.find(".//CS:getctag", NS)) == ctag


def test_supported_report_set_includes_sync_collection(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = _propfind(dav_client, _collection_url(username), dav_auth_header, _PROPFIND_REPORTS)
    assert response.status_code == 207
    tree = _tree(response)
    reports = tree.find(".//D:supported-report-set", NS)
    assert reports is not None
    assert reports.find(".//C:calendar-query", NS) is not None
    assert reports.find(".//C:calendar-multiget", NS) is not None
    assert reports.find(".//D:sync-collection", NS) is not None


def test_compat_propfind_calendar_data_is_projected(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    found = _propfind(
        dav_client,
        _compat_url(username),
        {**dav_auth_header, "User-Agent": _APPLE_UA},
        _PROPFIND_CALENDAR_DATA,
    )
    assert found.status_code == 207
    data = _text(_tree(found).find(".//C:calendar-data", NS))
    assert "SUMMARY" in data
    assert "VALARM" in data
    assert "CATEGORIES" not in data
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" not in data


def test_compat_calendar_query_uses_compat_hrefs_and_projection(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    original = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, _dav_url(username), dav_auth_header, original)
    assert created.status_code == 201

    query = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
        b"<D:prop><D:getetag/><C:calendar-data/></D:prop>"
        b'<C:filter><C:comp-filter name="VCALENDAR">'
        b'<C:comp-filter name="VEVENT"/></C:comp-filter></C:filter>'
        b"</C:calendar-query>"
    )
    response = dav_client.request(
        "REPORT",
        _collection_url(username, root="/compat"),
        headers={
            **dav_auth_header,
            "User-Agent": _APPLE_UA,
            "Content-Type": "application/xml",
            "Depth": "1",
        },
        content=query,
        follow_redirects=False,
    )
    assert response.status_code == 207
    tree = _tree(response)
    href = _text(tree.find(".//D:href", NS))
    assert href.startswith(f"/compat/calendars/{username}/calendar/")
    data = _text(tree.find(".//C:calendar-data", NS))
    assert "SUMMARY" in data
    assert "CATEGORIES" not in data
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" not in data
