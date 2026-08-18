"""Self-loop: this server's /dav/ is the remote CalDAV, synced into another user."""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService
from meridian.main import create_app
from meridian.sync.engine import SyncEngine
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_ICS_TYPE = "text/calendar; charset=utf-8"
_LOGIN_PASSWORD = "login-pw"
_REMOTE_HOST = "meridian.test"
_HOP_BY_HOP = {
    "connection",
    "content-encoding",
    "content-length",
    "host",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


@pytest.fixture
def dav_app(integration_settings: Settings, migrated_database: None) -> FastAPI:
    del migrated_database
    return create_app(integration_settings)


@pytest.fixture
def dav_client(dav_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(dav_app) as client:
        yield client


def _basic_auth(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _vevent(*, uid: str, dtstart: str, dtend: str, summary: str) -> str:
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Meridian//selfloop//EN",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dtstart}",
            f"DTEND:{dtend}",
            f"SUMMARY:{summary}",
            "END:VEVENT",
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
    assert response.status_code in {201, 204}, response.text


def _forward(dav_client: TestClient, request: httpx.Request) -> httpx.Response:
    path = request.url.path
    query = request.url.query.decode("ascii") if request.url.query else ""
    if query:
        path = f"{path}?{query}"
    headers = {
        key: value for key, value in request.headers.items() if key.lower() not in _HOP_BY_HOP
    }
    response = dav_client.request(
        request.method,
        path,
        headers=headers,
        content=request.content,
        follow_redirects=False,
    )
    out_headers = {
        key: value for key, value in response.headers.items() if key.lower() not in _HOP_BY_HOP
    }
    return httpx.Response(response.status_code, headers=out_headers, content=response.content)


def _requested_urls(router: respx.MockRouter) -> list[str]:
    return [f"{call.request.method} {call.request.url}" for call in router.calls]


async def test_sync_engine_imports_this_servers_dav(
    dav_client: TestClient,
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("meridian.sync.client.asyncio.sleep", _no_sleep)

    remote_username = f"loop-r-{uuid.uuid4().hex[:12]}"
    local_username = f"loop-l-{uuid.uuid4().hex[:12]}"
    uid_a = f"loop-a-{uuid.uuid4().hex}@meridian.test"
    uid_b = f"loop-b-{uuid.uuid4().hex}@meridian.test"
    calendar_url = f"http://{_REMOTE_HOST}/dav/calendars/{remote_username}/calendar/"

    engine_db = create_engine(integration_settings)
    factory = create_session_factory(engine_db)
    try:
        async with session_scope(factory) as session:
            users = UserService()
            await users.create_user(
                session,
                username=remote_username,
                password=_LOGIN_PASSWORD,
                tzid=TEST_USER_TZID,
                runtime=runtime_settings,
            )
            created_dav = await users.create_dav_password(
                session, username=remote_username, label="loop"
            )
            dav_password = created_dav.password

        remote_auth = _basic_auth(remote_username, dav_password)
        _put(
            dav_client,
            remote_auth,
            remote_username,
            "loop-a.ics",
            _vevent(
                uid=uid_a,
                dtstart="20260907T010000Z",
                dtend="20260907T020000Z",
                summary="Loop A",
            ),
        )
        _put(
            dav_client,
            remote_auth,
            remote_username,
            "loop-b.ics",
            _vevent(
                uid=uid_b,
                dtstart="20260907T030000Z",
                dtend="20260907T040000Z",
                summary="Loop B",
            ),
        )

        async with session_scope(factory) as session:
            local_user = await UserService().create_user(
                session,
                username=local_username,
                password=_LOGIN_PASSWORD,
                tzid=TEST_USER_TZID,
                runtime=runtime_settings,
            )
            local_user_id = local_user.id
            source = await ExternalSourceService().create(
                session,
                user_id=local_user_id,
                name="Self loop",
                base_url=calendar_url,
                username=remote_username,
                password=dav_password,
                runtime=runtime_settings,
                app_secret=integration_settings.app_secret,
            )
            source_id = source.id

        with respx.mock(assert_all_called=False) as router:
            router.route(host=_REMOTE_HOST).mock(
                side_effect=lambda request: _forward(dav_client, request)
            )
            result = await SyncEngine(
                factory,
                runtime=runtime_settings,
                app_secret=integration_settings.app_secret,
            ).sync_source(source_id)
            requested = _requested_urls(router)

        assert result.error is None, f"sync failed: {result.error}; requests={requested}"
        assert result.more_pending is False
        assert result.resources_written == 2
        assert result.skipped_malformed == 0

        async with session_scope(factory) as session:
            mapped = await ExternalSourceService().list_collections(
                session, user_id=local_user_id, source_id=source_id
            )
            assert mapped
            live_uids: set[str | None] = set()
            external_collection_ids: list[int] = []
            for item in mapped:
                assert item.local_collection_id is not None
                collection = await CollectionService().get(session, item.local_collection_id)
                assert collection.source_type == SourceType.EXTERNAL
                assert collection.user_id == local_user_id
                external_collection_ids.append(collection.id)
                rows = await ResourceRepository().list_live(session, collection.id)
                live_uids.update(row.uid for row in rows)
            assert live_uids == {uid_a, uid_b}
            rows = await ResourceRepository().list_live(session, external_collection_ids[0])
            copy_resource_id = next(row.id for row in rows if row.uid == uid_a)

        headers = login(dav_client, (local_username, _LOGIN_PASSWORD))
        listed = dav_client.get("/api/v1/calendars")
        assert listed.status_code == 200, listed.text
        calendars = listed.json()["items"]
        external_cals = [item for item in calendars if item["source_type"] == SourceType.EXTERNAL]
        assert external_cals
        assert all(item["writable"] is False for item in external_cals)
        default_calendar_id = next(
            item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"]
        )

        copied = dav_client.post(
            f"/api/v1/events/{copy_resource_id}/copy",
            params={"to": default_calendar_id},
            headers=headers,
        )
        assert copied.status_code == 201, copied.text
        clone = copied.json()
        assert clone["uid"]
        assert clone["uid"] != uid_a
        assert clone["collection_id"] == default_calendar_id
    finally:
        await engine_db.dispose()
