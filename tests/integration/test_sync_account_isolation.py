"""外部 CalDAV 和 ICS 的账号隔离、停用和恢复。"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import get_clock
from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import SyncRunOutcome
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.external_sources.runs import ExternalSyncRunService
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.users.service import UserService
from meridian.sync.engine import SyncEngine
from meridian.sync.ics_feed import IcsFeedResponse
from tests.integration.conftest import login
from tests.integration.test_write_pipeline import SAMPLE

pytestmark = pytest.mark.integration

_SOURCES = "/api/v1/external-sources"
_FEEDS = "/api/v1/ics-import/subscriptions"


@pytest.mark.parametrize("is_admin", [False, True])
def test_personal_sync_history_and_foreign_sources(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    integration_settings: Settings,
    is_admin: bool,
) -> None:
    """两种源均允许本人分页，管理员访问别人的源时也返回 404。"""
    headers = login(api_client, api_account)
    caldav = api_client.post(
        _SOURCES, headers=headers, json={"name": "School", "base_url": "https://dav.example.test/"}
    )
    assert caldav.status_code == 201, caldav.text
    feed = api_client.post(
        _FEEDS,
        headers=headers,
        json={
            "name": "Feed",
            "url": "https://example.test/a.ics",
            "create_collection_name": "Feed",
        },
    )
    assert feed.status_code == 201, feed.text
    source_id = caldav.json()["id"]
    feed_id = feed.json()["id"]

    async def seed() -> None:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                other = await UserService().get_by_username(session, other_api_account[0])
                other.is_admin = is_admin
                for row_id in (source_id, feed_id):
                    for outcome in (SyncRunOutcome.SUCCESS, SyncRunOutcome.FAILURE):
                        await ExternalSyncRunService().record(
                            session,
                            source_id=row_id,
                            started_at=get_clock().now(),
                            outcome=outcome,
                            error="private failure" if outcome == SyncRunOutcome.FAILURE else None,
                        )
        finally:
            await engine.dispose()

    asyncio.run(seed())
    for row_id in (source_id, feed_id):
        url = f"{_SOURCES}/{row_id}/runs"
        first = api_client.get(url, params={"limit": 1})
        assert first.status_code == 200, first.text
        page = first.json()
        assert page["items"][0]["error"] == "private failure"
        assert page["next_cursor"]
        second = api_client.get(url, params={"cursor": page["next_cursor"]}).json()
        assert [item["outcome"] for item in second["items"]] == ["success"]
        filtered = api_client.get(url, params={"outcome": "failure"}).json()
        assert filtered["items"] == page["items"]

    api_client.cookies.clear()
    other_headers = login(api_client, other_api_account)
    for url in (_SOURCES, _FEEDS):
        assert api_client.get(url).json()["items"] == []
    for row_id in (source_id, feed_id):
        assert api_client.get(f"{_SOURCES}/{row_id}/runs").status_code == 404
    for url in (f"{_SOURCES}/{source_id}", f"{_FEEDS}/{feed_id}"):
        assert (
            api_client.patch(url, json={"enabled": False}, headers=other_headers).status_code == 404
        )
        assert api_client.post(f"{url}/sync", headers=other_headers).status_code == 404
    assert api_client.delete(f"{_SOURCES}/{source_id}", headers=other_headers).status_code == 404
    unsubscribe = api_client.post(
        f"{_FEEDS}/{feed_id}/unsubscribe", json={"delete_events": True}, headers=other_headers
    )
    assert unsubscribe.status_code == 404


async def test_inactive_owner_blocks_dispatch_and_queued_sync(
    integration_settings: Settings,
    api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """停用时跳过调度和强制同步，重新启用后仍保留原来的源。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    runtime = RuntimeSettings.defaults()
    sources = ExternalSourceService()
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, api_account[0])
            source = await sources.create(
                session,
                user_id=user.id,
                name="CalDAV",
                base_url="https://dav.example.test/",
                username=None,
                password=None,
                runtime=runtime,
                app_secret=integration_settings.app_secret,
            )
            user.is_active = False
        sync = SyncEngine(factory, runtime=runtime, app_secret=integration_settings.app_secret)
        async with session_scope(factory) as session:
            assert source.id not in {s.id for s in await sources.list_due(session, runtime=runtime)}
        with monkeypatch.context() as patch:

            def unexpected_request(*args: object, **kwargs: object) -> None:
                pytest.fail("停用账号不得连接外部源")

            patch.setattr("meridian.sync.engine.CalDavClient", unexpected_request)
            result = await sync.sync_source(source.id, force=True)
            assert result.error and not result.more_pending
        async with session_scope(factory) as session:
            owner = await UserService().get(session, user.id)
            owner.is_active = True
            await session.flush()
            assert source.id in {s.id for s in await sources.list_due(session, runtime=runtime)}
    finally:
        await engine.dispose()


async def test_ics_owner_disabled_during_fetch(
    integration_settings: Settings,
    api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """账号在网络请求期间被停用时，丢弃远端快照。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    runtime = RuntimeSettings.defaults()
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, api_account[0])
            calendars = await CollectionService().list_calendars(session, user.id)
            source = await ExternalSourceService().create_ics_subscription(
                session,
                user_id=user.id,
                name="Feed",
                url="https://example.test/a.ics",
                collection_id=calendars[0].id,
                runtime=runtime,
                app_secret=integration_settings.app_secret,
            )

        async def fetch(*args: object, **kwargs: object) -> IcsFeedResponse:
            async with session_scope(factory) as session:
                owner = await UserService().get(session, user.id)
                owner.is_active = False
            return IcsFeedResponse(body=SAMPLE, etag="new", last_modified=None)

        monkeypatch.setattr("meridian.sync.engine.fetch_ics_feed", fetch)
        sync = SyncEngine(factory, runtime=runtime, app_secret=integration_settings.app_secret)
        result = await sync.sync_source(source.id, force=True)
        assert result.error and result.resources_written == 0
        async with session_scope(factory) as session:
            assert await ExternalSyncRunService().list_page(session, source_id=source.id) == []
    finally:
        await engine.dispose()
