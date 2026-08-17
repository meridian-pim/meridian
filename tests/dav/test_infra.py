"""DAV 基础设施：well-known 301、OPTIONS、401、租户隔离。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.dav.errors import WWW_AUTHENTICATE
from meridian.dav.methods import DAV_COMPLIANCE
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.service import AppSettingsService, invalidate_snapshot_cache

pytestmark = pytest.mark.dav

_PROPFIND = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:"><D:prop><D:displayname/></D:prop></D:propfind>'
)


def test_well_known_caldav_propfind_redirects(dav_client: TestClient) -> None:
    response = dav_client.request(
        "PROPFIND",
        "/.well-known/caldav",
        headers={"Depth": "0"},
        content=_PROPFIND,
        follow_redirects=False,
    )
    assert response.status_code == 301
    assert response.headers["location"] == "/dav/"


def test_well_known_carddav_get_redirects(dav_client: TestClient) -> None:
    response = dav_client.request("GET", "/.well-known/carddav", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/dav/"


def test_options_root_unauthenticated(dav_client: TestClient) -> None:
    response = dav_client.request("OPTIONS", "/dav/", follow_redirects=False)
    assert response.status_code == 200
    assert response.headers["dav"] == DAV_COMPLIANCE
    allow = {part.strip() for part in response.headers["allow"].split(",")}
    assert allow == {"OPTIONS", "PROPFIND"}


def test_options_collection_unauthenticated(dav_client: TestClient) -> None:
    response = dav_client.request(
        "OPTIONS", "/dav/calendars/anyone/calendar/", follow_redirects=False
    )
    assert response.status_code == 200
    assert response.headers["dav"] == DAV_COMPLIANCE
    allow = {part.strip() for part in response.headers["allow"].split(",")}
    assert "PROPFIND" in allow
    assert "MKCALENDAR" in allow
    assert "DELETE" in allow


def test_propfind_root_requires_auth(dav_client: TestClient) -> None:
    response = dav_client.request(
        "PROPFIND",
        "/dav/",
        headers={"Depth": "0"},
        content=_PROPFIND,
        follow_redirects=False,
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == WWW_AUTHENTICATE


def test_collection_missing_slash_redirects(dav_client: TestClient) -> None:
    response = dav_client.request(
        "PROPFIND", "/dav/calendars/alice/calendar", follow_redirects=False
    )
    assert response.status_code == 301
    assert response.headers["location"].endswith("/dav/calendars/alice/calendar/")


def test_tenant_mismatch_is_forbidden(
    dav_client: TestClient, dav_auth_header: dict[str, str]
) -> None:
    response = dav_client.request(
        "PROPFIND",
        "/dav/calendars/not-the-owner/",
        headers={**dav_auth_header, "Depth": "0"},
        content=_PROPFIND,
        follow_redirects=False,
    )
    assert response.status_code == 403


async def test_propfind_oversized_xml_is_rejected(
    dav_client: TestClient,
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            await AppSettingsService().set(session, "dav.max_resource_size", 1024, actor_id=None)
        invalidate_snapshot_cache()
        response = dav_client.request(
            "PROPFIND",
            "/dav/",
            headers={**dav_auth_header, "Depth": "0"},
            content=b"<D:propfind xmlns:D='DAV:'>" + b"x" * 1100 + b"</D:propfind>",
            follow_redirects=False,
        )
        assert response.status_code == 413
    finally:
        try:
            async with session_scope(factory) as session:
                await AppSettingsService().unset(session, "dav.max_resource_size", actor_id=None)
        finally:
            await engine.dispose()
        invalidate_snapshot_cache()
