"""DAV VALARM 往返与 has_alarms 投影。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.session import create_engine, create_session_factory
from meridian.db.types import CollectionType
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService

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


async def _has_alarms(settings: Settings, username: str, href: str) -> bool:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().get_by_slug(
                session, user.id, CollectionType.CALENDAR, "calendar"
            )
            resource = await ResourceRepository().get_by_href(session, collection.id, href)
            assert resource is not None
            idx = await session.get(CalendarIndex, resource.id)
            assert idx is not None
            return idx.has_alarms
    finally:
        await engine.dispose()


def test_apple_valarm_roundtrip_and_x_apple(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    created = _put(
        dav_client,
        username,
        dav_auth_header,
        "apple-alarm.ics",
        ics_fixture("apple-event-rrule-alarm.ics"),
    )
    assert created.status_code == 201
    response = dav_client.get(_url(username, "apple-alarm.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    text = response.text
    assert "BEGIN:VALARM" in text
    assert "TRIGGER:-PT1H" in text
    assert "ACTION:DISPLAY" in text
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in text
    assert "END:VALARM" in text


def test_korganizer_valarm_roundtrip(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
) -> None:
    username, _password = dav_account
    created = _put(
        dav_client,
        username,
        dav_auth_header,
        "korg-alarm.ics",
        ics_fixture("korganizer-alarm.ics"),
    )
    assert created.status_code == 201
    response = dav_client.get(_url(username, "korg-alarm.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    text = response.text
    assert "BEGIN:VALARM" in text
    assert "ACTION:DISPLAY" in text
    assert "TRIGGER;VALUE=DURATION:-PT30M" in text
    assert "REPEAT:2" in text
    assert "DURATION:PT15M" in text
    assert "X-KDE-KCALCORE-ENABLED:TRUE" in text


async def test_put_sets_has_alarms(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    ics_fixture: Callable[[str], bytes],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    created = _put(
        dav_client,
        username,
        dav_auth_header,
        "alarm-index.ics",
        ics_fixture("apple-event-rrule-alarm.ics"),
    )
    assert created.status_code == 201
    assert await _has_alarms(integration_settings, username, "alarm-index.ics") is True

    korg = _put(
        dav_client,
        username,
        dav_auth_header,
        "korg-index.ics",
        ics_fixture("korganizer-alarm.ics"),
    )
    assert korg.status_code == 201
    assert await _has_alarms(integration_settings, username, "korg-index.ics") is True
