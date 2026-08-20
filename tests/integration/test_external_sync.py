"""外部 CalDAV 同步：ETag fallback、增量、远端删除与已有数据上的错误。"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.config import Settings
from meridian.db.models.external import ExternalSource, ExternalSyncRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService
from meridian.sync.engine import SyncEngine, SyncRunResult
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_BASE = "https://cal.example.test"
_DAV = f"{_BASE}/dav/"
_WELL_KNOWN = f"{_BASE}/.well-known/caldav"
_EVENT_HREF = "/dav/event-a.ics"
_EVENT_URL = f"{_BASE}{_EVENT_HREF}"
_SYNC_TOKEN_NEW = "http://cal.example.test/ns/sync/2"
_SYNC_TOKEN_3 = "http://cal.example.test/ns/sync/3"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)

SAMPLE_A = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//external-sync-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:external-sync-a@meridian.test
DTSTART:20260907T010000Z
DTEND:20260907T020000Z
SUMMARY:Sync A
END:VEVENT
END:VCALENDAR
"""

SAMPLE_A_UPDATED = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//external-sync-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:external-sync-a@meridian.test
DTSTART:20260907T010000Z
DTEND:20260907T020000Z
SUMMARY:Sync A updated
END:VEVENT
END:VCALENDAR
"""


def _multistatus(*responses: str, sync_token: str | None = None) -> bytes:
    inner = "".join(responses)
    token = f"<D:sync-token>{sync_token}</D:sync-token>" if sync_token else ""
    return (
        f'<?xml version="1.0" encoding="utf-8"?><D:multistatus {_NS}>{inner}{token}</D:multistatus>'
    ).encode()


def _response(
    href: str,
    *,
    displayname: str | None = None,
    collection: bool = False,
    calendar: bool = False,
    ctag: str | None = None,
    sync_token: str | None = None,
    etag: str | None = None,
    reports: str | None = None,
    calendar_data: bytes | None = None,
) -> str:
    props: list[str] = []
    if displayname is not None:
        props.append(f"<D:displayname>{displayname}</D:displayname>")
    if ctag is not None:
        props.append(f"<CS:getctag>{ctag}</CS:getctag>")
    if sync_token is not None:
        props.append(f"<D:sync-token>{sync_token}</D:sync-token>")
    if etag is not None:
        props.append(f"<D:getetag>{etag}</D:getetag>")
    types: list[str] = []
    if collection:
        types.append("<D:collection/>")
    if calendar:
        types.append("<C:calendar/>")
    if types:
        props.append(f"<D:resourcetype>{''.join(types)}</D:resourcetype>")
    if reports is not None:
        props.append(f"<D:supported-report-set>{reports}</D:supported-report-set>")
    if calendar_data is not None:
        text = calendar_data.decode("utf-8")
        props.append(f"<C:calendar-data><![CDATA[{text}]]></C:calendar-data>")
    return (
        "<D:response>"
        f"<D:href>{href}</D:href>"
        "<D:propstat><D:prop>"
        f"{''.join(props)}"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
        "</D:response>"
    )


def _deleted_response(href: str) -> str:
    return (
        "<D:response>"
        f"<D:href>{href}</D:href>"
        "<D:status>HTTP/1.1 404 Not Found</D:status>"
        "</D:response>"
    )


_CALENDAR_207 = _multistatus(
    _response(
        "/dav/",
        displayname="Work",
        collection=True,
        calendar=True,
        ctag="42",
        sync_token="http://cal.example.test/ns/sync/1",
        reports="sync-collection",
    )
)

_ETAG_CALENDAR_207 = _multistatus(
    _response(
        "/dav/",
        displayname="Work",
        collection=True,
        calendar=True,
        ctag="42",
    )
)

_ETAG_DEPTH1_207 = _multistatus(
    _response("/dav/", collection=True, calendar=True, etag='"col-etag"'),
    _response(_EVENT_HREF, etag='"etag-a"'),
)

_SYNC_ONE_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"'),
    sync_token=_SYNC_TOKEN_NEW,
)

_MULTIGET_ONE_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"', calendar_data=SAMPLE_A),
)

_SYNC_CHANGED_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a2"'),
    sync_token=_SYNC_TOKEN_3,
)

_MULTIGET_UPDATED_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a2"', calendar_data=SAMPLE_A_UPDATED),
)

_SYNC_DELETE_207 = _multistatus(
    _deleted_response(_EVENT_HREF),
    sync_token=_SYNC_TOKEN_3,
)


def _report_handler(
    *,
    sync_bodies: Sequence[bytes],
    multiget_bodies: Sequence[bytes],
) -> Callable[[httpx.Request], httpx.Response]:
    sync_iter = iter(sync_bodies)
    mg_iter = iter(multiget_bodies)
    last_sync = sync_bodies[-1]
    last_mg = multiget_bodies[-1]

    def _handler(request: httpx.Request) -> httpx.Response:
        if b"calendar-multiget" in request.content:
            return httpx.Response(207, content=next(mg_iter, last_mg))
        return httpx.Response(207, content=next(sync_iter, last_sync))

    return _handler


def _mock_calendar_source(
    router: respx.MockRouter,
    *,
    sync_bodies: Sequence[bytes] = (_SYNC_ONE_207,),
    multiget_bodies: Sequence[bytes] = (_MULTIGET_ONE_207,),
    on_propfind: Callable[[httpx.Request], httpx.Response] | None = None,
) -> None:
    router.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))

    def _default_propfind(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(207, content=_CALENDAR_207)

    router.route(method="PROPFIND", url=_DAV).mock(side_effect=on_propfind or _default_propfind)
    router.route(method="REPORT", url=_DAV).mock(
        side_effect=_report_handler(sync_bodies=sync_bodies, multiget_bodies=multiget_bodies)
    )


def _mock_etag_source(router: respx.MockRouter) -> None:
    router.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))

    def _propfind(request: httpx.Request) -> httpx.Response:
        depth = request.headers.get("depth", "0")
        body = _ETAG_DEPTH1_207 if depth == "1" else _ETAG_CALENDAR_207
        return httpx.Response(207, content=body)

    router.route(method="PROPFIND", url=_DAV).mock(side_effect=_propfind)

    def _report(request: httpx.Request) -> httpx.Response:
        if b"calendar-multiget" in request.content:
            return httpx.Response(207, content=_MULTIGET_ONE_207)
        return httpx.Response(405)

    router.route(method="REPORT", url=_DAV).mock(side_effect=_report)
    router.route(method="GET", url=_EVENT_URL).mock(
        return_value=httpx.Response(200, content=SAMPLE_A)
    )


@asynccontextmanager
async def _harness(
    integration_settings: Settings,
) -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], respx.MockRouter]]:
    with respx.mock(assert_all_called=False) as router:
        engine_db = create_engine(integration_settings)
        factory = create_session_factory(engine_db)
        try:
            yield factory, router
        finally:
            await engine_db.dispose()


async def _seed_source(
    factory: async_sessionmaker[AsyncSession],
    *,
    runtime: RuntimeSettings,
    app_secret: str,
) -> tuple[int, int]:
    async with session_scope(factory) as session:
        user = await UserService().create_user(
            session,
            username=f"ext-sync-{uuid.uuid4().hex[:12]}",
            password="pw",
            tzid=TEST_USER_TZID,
            runtime=runtime,
        )
        view = await ExternalSourceService().create(
            session,
            user_id=user.id,
            name="School",
            base_url=_DAV,
            username="dav-user",
            password="caldav-pw",
            runtime=runtime,
            app_secret=app_secret,
        )
        return view.id, user.id


async def _engine_sync(
    factory: async_sessionmaker[AsyncSession],
    source_id: int,
    *,
    app_secret: str,
) -> SyncRunResult:
    return await SyncEngine(
        factory,
        runtime=RuntimeSettings.defaults(),
        app_secret=app_secret,
    ).sync_source(source_id)


async def _mapped_state(
    factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    source_id: int,
) -> tuple[int, str | None, list[tuple[int, str | None, str | None, str]]]:
    async with session_scope(factory) as session:
        collections = await ExternalSourceService().list_collections(
            session, user_id=user_id, source_id=source_id
        )
        assert len(collections) == 1
        mapped = collections[0]
        assert mapped.local_collection_id is not None
        rows = await ResourceRepository().list_live(session, mapped.local_collection_id)
        live = [(row.id, row.external_href, row.external_etag, row.raw_data) for row in rows]
        return mapped.local_collection_id, mapped.remote_sync_token, live


async def test_etag_fallback_imports_event(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_etag_source(router)
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        result = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)

        assert result.error is None
        assert result.resources_written == 1
        local_id, token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert token is None
        assert len(live) == 1
        _resource_id, href, etag, raw = live[0]
        assert href == _EVENT_HREF
        assert etag in {'"etag-a"', None}
        assert "SUMMARY:Sync A" in raw
        async with session_scope(factory) as session:
            rows = await ResourceRepository().list_live(session, local_id)
            assert rows[0].external_source_id == source_id


async def test_incremental_updates_etag_changed_event(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(
            router,
            sync_bodies=(_SYNC_ONE_207, _SYNC_CHANGED_207),
            multiget_bodies=(_MULTIGET_ONE_207, _MULTIGET_UPDATED_207),
        )
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        first = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert first.error is None
        assert first.resources_written == 1
        assert first.created_count == 1
        assert first.updated_count == 0
        _local_id, token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert token == _SYNC_TOKEN_NEW
        assert live[0][2] == '"etag-a"'
        assert "SUMMARY:Sync A updated" not in live[0][3]

        second = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert second.error is None
        assert second.resources_written == 1
        assert second.created_count == 0
        assert second.updated_count == 1
        _local_id, token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert token == _SYNC_TOKEN_3
        assert len(live) == 1
        assert live[0][1] == _EVENT_HREF
        assert live[0][2] == '"etag-a2"'
        assert "SUMMARY:Sync A updated" in live[0][3]


async def test_sync_collection_delete_soft_deletes_local(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(
            router,
            sync_bodies=(_SYNC_ONE_207, _SYNC_DELETE_207),
            multiget_bodies=(_MULTIGET_ONE_207,),
        )
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        first = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert first.error is None
        local_id, token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert token == _SYNC_TOKEN_NEW
        assert len(live) == 1
        resource_id = live[0][0]

        second = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert second.error is None
        assert second.resources_deleted == 1
        assert second.created_count == 0
        assert second.updated_count == 0
        _local_id, _token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert live == []
        async with session_scope(factory) as session:
            row = await ResourceRepository().get(session, resource_id)
            assert row is not None
            assert row.deleted_at is not None
            by_href = await ResourceRepository().get_by_href(session, local_id, row.href)
            assert by_href is not None
            assert by_href.deleted_at is not None


async def test_401_after_data_exists_keeps_imported_resource(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    fail = {"on": False}

    def _propfind(_request: httpx.Request) -> httpx.Response:
        if fail["on"]:
            return httpx.Response(401)
        return httpx.Response(207, content=_CALENDAR_207)

    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(router, on_propfind=_propfind)
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        first = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert first.error is None
        assert first.resources_written == 1

        fail["on"] = True
        second = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert second.error is not None
        assert "401" in second.error
        async with session_scope(factory) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            assert source.consecutive_failures >= 1
            assert source.last_error is not None
            runs = list(
                (
                    await session.scalars(
                        select(ExternalSyncRun)
                        .where(ExternalSyncRun.source_id == source_id)
                        .order_by(ExternalSyncRun.id)
                    )
                ).all()
            )
            assert len(runs) >= 2
            assert runs[-1].outcome == "failure"
            assert runs[-1].error is not None
            assert runs[0].outcome == "success"
            assert runs[0].created_count == 1
        _local_id, _token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert len(live) == 1
        assert live[0][1] == _EVENT_HREF


async def test_timeout_after_data_exists_keeps_imported_resource(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database

    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("meridian.sync.client.asyncio.sleep", _no_sleep)
    fail = {"on": False}

    def _propfind(_request: httpx.Request) -> httpx.Response:
        if fail["on"]:
            raise httpx.TimeoutException("timed out")
        return httpx.Response(207, content=_CALENDAR_207)

    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(router, on_propfind=_propfind)
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        first = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert first.error is None
        assert first.resources_written == 1

        fail["on"] = True
        second = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert second.error is not None
        async with session_scope(factory) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            assert source.consecutive_failures >= 1
            assert source.last_error is not None
        _local_id, _token, live = await _mapped_state(factory, user_id=user_id, source_id=source_id)
        assert len(live) == 1
        assert live[0][1] == _EVENT_HREF
        assert "SUMMARY:Sync A" in live[0][3]
