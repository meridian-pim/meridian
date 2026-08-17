"""DAV PUT/GET 保留 RRULE / EXDATE / RECURRENCE-ID。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.dav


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


def test_put_get_preserves_rrule_exdate_and_override(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    body = ics_fixture("apple-override-exdate.ics")
    created = _put(dav_client, username, dav_auth_header, "studio.ics", body)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "studio.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    text = response.text
    assert "RRULE:FREQ=WEEKLY;COUNT=8" in text
    assert "EXDATE;TZID=Asia/Shanghai:20260824T090000" in text
    assert "RECURRENCE-ID;TZID=Asia/Shanghai:20260831T090000" in text
    assert "DTSTART;TZID=Asia/Shanghai:20260831T140000" in text


def test_put_get_preserves_weekly_rrule(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    body = ics_fixture("apple-event-rrule-alarm.ics")
    created = _put(dav_client, username, dav_auth_header, "weekly.ics", body)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "weekly.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO" in response.text
    assert "UID:apple-event-rrule-alarm@meridian.test" in response.text
