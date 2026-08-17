"""DAV 全天 DATE 往返与内嵌 VTIMEZONE。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.formats.ical.canonical import canonical_bytes

pytestmark = pytest.mark.dav

_OUTLOOK_VTIMEZONE = b"""BEGIN:VCALENDAR
BEGIN:VTIMEZONE
TZID:Meridian/Custom
BEGIN:STANDARD
DTSTART:19700101T000000
TZOFFSETFROM:+0800
TZOFFSETTO:+0800
TZNAME:CST
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:tz@x
DTSTART;TZID=Meridian/Custom:20260817T090000
DTEND;TZID=Meridian/Custom:20260817T100000
SUMMARY:custom tz
END:VEVENT
END:VCALENDAR
"""


def _url(username: str, href: str) -> str:
    return f"/dav/calendars/{username}/calendar/{href}"


def _put(
    client: TestClient,
    username: str,
    auth: dict[str, str],
    href: str,
    body: bytes,
) -> Any:
    headers = {**auth, "Content-Type": "text/calendar"}
    return client.put(_url(username, href), content=body, headers=headers)


def test_all_day_date_values_byte_equivalent_after_put_get(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    raw = ics_fixture("apple-allday.ics")
    created = _put(dav_client, username, dav_auth_header, "allday.ics", raw)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "allday.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    stored = canonical_bytes(response.content)
    expected = canonical_bytes(raw)
    assert b"DTSTART;VALUE=DATE:20260817" in stored
    assert b"DTEND;VALUE=DATE:20260818" in stored
    start = stored[stored.index(b"DTSTART;VALUE=DATE:20260817") :].split(b"\r\n", 1)[0]
    end = stored[stored.index(b"DTEND;VALUE=DATE:20260818") :].split(b"\r\n", 1)[0]
    exp_start = expected[expected.index(b"DTSTART;VALUE=DATE:20260817") :].split(b"\r\n", 1)[0]
    exp_end = expected[expected.index(b"DTEND;VALUE=DATE:20260818") :].split(b"\r\n", 1)[0]
    assert start == exp_start
    assert end == exp_end


def test_embedded_vtimezone_survives_put_get(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "custom-tz.ics", _OUTLOOK_VTIMEZONE)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "custom-tz.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    text = response.text
    assert "BEGIN:VTIMEZONE" in text
    assert "TZID:Meridian/Custom" in text
    assert "DTSTART;TZID=Meridian/Custom:20260817T090000" in text
    assert "END:VTIMEZONE" in text
