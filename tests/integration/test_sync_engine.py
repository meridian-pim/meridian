"""外部 CalDAV 拉取引擎。"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.config import Settings
from meridian.db.models.external import ExternalSource, ExternalSyncRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ActorType, ChangeSource, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService
from meridian.sync.engine import SyncEngine, SyncRunResult
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_BASE = "https://cal.example.test"
_DAV = f"{_BASE}/dav/"
_WELL_KNOWN = f"{_BASE}/.well-known/caldav"
_EVENT_HREF = "/dav/event-a.ics"
_EVENT_B_HREF = "/dav/event-b.ics"
_SYNC_TOKEN_NEW = "http://cal.example.test/ns/sync/2"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)

SAMPLE_A = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//sync-engine-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:sync-engine-a@meridian.test
DTSTART:20260907T010000Z
DTEND:20260907T020000Z
SUMMARY:Sync A
END:VEVENT
END:VCALENDAR
"""

SAMPLE_B = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//sync-engine-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:sync-engine-b@meridian.test
DTSTART:20260908T010000Z
DTEND:20260908T020000Z
SUMMARY:Sync B
END:VEVENT
END:VCALENDAR
"""

MALFORMED = b"BEGIN:VCALENDAR\nNOT-A-VEVENT\nEND:VCALENDAR\n"

_VALID_SYNC_TOKEN_ERROR = (
    b'<?xml version="1.0" encoding="utf-8"?><D:error xmlns:D="DAV:"><D:valid-sync-token/></D:error>'
)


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

_SYNC_ONE_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"'),
    sync_token=_SYNC_TOKEN_NEW,
)

_MULTIGET_ONE_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"', calendar_data=SAMPLE_A),
)

_SYNC_TWO_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"'),
    _response(_EVENT_B_HREF, etag='"etag-b"'),
    sync_token=_SYNC_TOKEN_NEW,
)

_MULTIGET_ONE_GOOD_ONE_BAD_207 = _multistatus(
    _response(_EVENT_HREF, etag='"etag-a"', calendar_data=SAMPLE_A),
    _response(_EVENT_B_HREF, etag='"etag-b"', calendar_data=MALFORMED),
)


def _report_handler(
    *,
    sync_body: bytes,
    multiget_body: bytes,
    sync_first: httpx.Response | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    remaining_first = [sync_first] if sync_first is not None else []

    def _handler(request: httpx.Request) -> httpx.Response:
        content = request.content
        if b"calendar-multiget" in content:
            return httpx.Response(207, content=multiget_body)
        if remaining_first:
            return remaining_first.pop(0)
        return httpx.Response(207, content=sync_body)

    return _handler


def _mock_calendar_source(
    router: respx.MockRouter,
    *,
    sync_body: bytes = _SYNC_ONE_207,
    multiget_body: bytes = _MULTIGET_ONE_207,
    sync_first: httpx.Response | None = None,
) -> None:
    router.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))
    router.route(method="PROPFIND", url=_DAV).mock(
        return_value=httpx.Response(207, content=_CALENDAR_207)
    )
    router.route(method="REPORT", url=_DAV).mock(
        side_effect=_report_handler(
            sync_body=sync_body, multiget_body=multiget_body, sync_first=sync_first
        )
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
            username=f"sync-eng-{uuid.uuid4().hex[:12]}",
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


async def test_sync_collection_writes_resource_and_history(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(router)
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        result = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)

        assert result.error is None
        assert result.more_pending is False
        assert result.resources_written == 1
        assert result.created_count == 1
        assert result.updated_count == 0
        assert result.skipped_malformed == 0

        async with session_scope(factory) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            assert source.last_error is None
            assert source.last_success_at is not None
            assert source.consecutive_failures == 0
            collections = await ExternalSourceService().list_collections(
                session, user_id=user_id, source_id=source_id
            )
            assert len(collections) == 1
            mapped = collections[0]
            assert mapped.local_collection_id is not None
            assert mapped.remote_sync_token == _SYNC_TOKEN_NEW
            assert mapped.last_error is None
            rows = await ResourceRepository().list_live(session, mapped.local_collection_id)
            assert len(rows) == 1
            resource = rows[0]
            assert resource.source_type == SourceType.EXTERNAL
            assert resource.external_href == _EVENT_HREF
            assert resource.external_etag == '"etag-a"'
            assert resource.external_source_id == source_id
            versions = await HistoryService().list_versions(session, resource.id)
            assert len(versions) == 1
            assert versions[0].actor_type == ActorType.EXTERNAL
            assert versions[0].source == ChangeSource.SYNC
            runs = list(
                (
                    await session.scalars(
                        select(ExternalSyncRun).where(ExternalSyncRun.source_id == source_id)
                    )
                ).all()
            )
            assert len(runs) == 1
            assert runs[0].outcome == "success"
            assert runs[0].created_count == 1
            assert runs[0].updated_count == 0
            assert runs[0].deleted_count == 0
            assert runs[0].error is None


async def test_valid_sync_token_retries_with_empty_token(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(
            router,
            sync_first=httpx.Response(403, content=_VALID_SYNC_TOKEN_ERROR),
        )
        source_id, _user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        result = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert result.error is None
        assert result.resources_written == 1


async def test_malformed_ics_skipped_other_event_imported(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
) -> None:
    del migrated_database
    async with _harness(integration_settings) as (factory, router):
        _mock_calendar_source(
            router,
            sync_body=_SYNC_TWO_207,
            multiget_body=_MULTIGET_ONE_GOOD_ONE_BAD_207,
        )
        source_id, user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        result = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert result.error is None
        assert result.skipped_malformed == 1
        assert result.resources_written == 1

        async with session_scope(factory) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            assert source.last_error is None
            assert source.last_success_at is not None
            collections = await ExternalSourceService().list_collections(
                session, user_id=user_id, source_id=source_id
            )
            local_id = collections[0].local_collection_id
            assert local_id is not None
            rows = await ResourceRepository().list_live(session, local_id)
            assert [row.external_href for row in rows] == [_EVENT_HREF]


async def test_remote_500_records_failure_without_raising(
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database

    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("meridian.sync.client.asyncio.sleep", _no_sleep)
    async with _harness(integration_settings) as (factory, router):
        router.route(method="PROPFIND", url=_WELL_KNOWN).mock(return_value=httpx.Response(404))
        router.route(method="PROPFIND", url=_DAV).mock(
            return_value=httpx.Response(500, content=b"oops")
        )
        source_id, _user_id = await _seed_source(
            factory, runtime=runtime_settings, app_secret=integration_settings.app_secret
        )
        result = await _engine_sync(factory, source_id, app_secret=integration_settings.app_secret)
        assert result.error is not None
        assert result.resources_written == 0

        async with session_scope(factory) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            assert source.consecutive_failures == 1
            assert source.last_error is not None
            assert source.last_success_at is None
