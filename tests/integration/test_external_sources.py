"""外部 CalDAV 源领域服务。"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.collection import DavCollection
from meridian.db.models.external import ExternalCollection, ExternalSource
from meridian.db.types import CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.external_sources.schemas import RemoteCollectionHint
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_PASSWORD = "caldav-source-pw"
_PASSWORD_ROTATED = "caldav-source-pw-rotated"


async def _create_user(session: AsyncSession, runtime: RuntimeSettings) -> int:
    user = await UserService().create_user(
        session,
        username=f"u-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    return user.id


def _assert_view_has_no_secrets(view: object) -> None:
    assert not hasattr(view, "password")
    assert not hasattr(view, "encrypted_credentials")


async def test_create_encrypts_and_view_hides_password(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    app_secret = integration_settings.app_secret
    view = await service.create(
        db_session,
        user_id=user_id,
        name="  School  ",
        base_url="  https://cal.example/dav/  ",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=app_secret,
    )
    assert view.name == "School"
    assert view.base_url == "https://cal.example/dav/"
    assert view.username == "dav-user"
    assert view.kind == "caldav"
    assert view.enabled is True
    assert view.stopped is False
    _assert_view_has_no_secrets(view)

    row = await db_session.get(ExternalSource, view.id)
    assert row is not None
    assert row.encrypted_credentials is not None
    assert row.encrypted_credentials != _PASSWORD.encode()
    assert await service.decrypt_password(db_session, view.id, app_secret=app_secret) == _PASSWORD
    assert await service.decrypt_password(db_session, row, app_secret=app_secret) == _PASSWORD


async def test_list_and_get_owned(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    other_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    created = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=integration_settings.app_secret,
    )
    listed = await service.list_for_user(db_session, user_id=user_id, runtime=runtime_settings)
    assert [item.id for item in listed] == [created.id]
    fetched = await service.get_owned(
        db_session, user_id=user_id, source_id=created.id, runtime=runtime_settings
    )
    assert fetched.id == created.id
    empty = await service.list_for_user(db_session, user_id=other_id, runtime=runtime_settings)
    assert empty == []
    _assert_view_has_no_secrets(fetched)


async def test_update_password_rotates_ciphertext(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    app_secret = integration_settings.app_secret
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=app_secret,
    )
    row = await db_session.get(ExternalSource, view.id)
    assert row is not None
    assert row.encrypted_credentials is not None
    old_blob = bytes(row.encrypted_credentials)

    updated = await service.update(
        db_session,
        user_id=user_id,
        source_id=view.id,
        runtime=runtime_settings,
        app_secret=app_secret,
        password=_PASSWORD_ROTATED,
    )
    _assert_view_has_no_secrets(updated)
    await db_session.refresh(row)
    assert row.encrypted_credentials is not None
    assert row.encrypted_credentials != old_blob
    assert (
        await service.decrypt_password(db_session, view.id, app_secret=app_secret)
        == _PASSWORD_ROTATED
    )


async def test_is_due_never_synced_then_false_after_success(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=integration_settings.app_secret,
        sync_interval_seconds=3600,
    )
    row = await db_session.get(ExternalSource, view.id)
    assert row is not None
    assert service.is_due(row, runtime=runtime_settings) is True
    due = await service.list_due(db_session, runtime=runtime_settings)
    assert any(item.id == view.id for item in due)

    await service.record_success(db_session, source_id=view.id)
    await db_session.refresh(row)
    assert service.is_due(row, runtime=runtime_settings) is False
    due_after = await service.list_due(db_session, runtime=runtime_settings)
    assert all(item.id != view.id for item in due_after)


async def test_record_failure_disables_after_max_failures(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    runtime = replace(runtime_settings, sync=replace(runtime_settings.sync, max_failures=2))
    user_id = await _create_user(db_session, runtime)
    service = ExternalSourceService()
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime,
        app_secret=integration_settings.app_secret,
    )
    first = await service.record_failure(
        db_session, source_id=view.id, error="boom 1", runtime=runtime
    )
    assert first.enabled is True
    assert first.consecutive_failures == 1
    assert first.stopped is False
    _assert_view_has_no_secrets(first)

    second = await service.record_failure(
        db_session, source_id=view.id, error="boom 2", runtime=runtime
    )
    assert second.enabled is False
    assert second.consecutive_failures == 2
    assert second.stopped is True
    assert second.last_error == "boom 2"

    row = await db_session.get(ExternalSource, view.id)
    assert row is not None
    assert row.enabled is False
    assert service.is_due(row, runtime=runtime) is False


async def test_reenable_resets_failures(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    runtime = replace(runtime_settings, sync=replace(runtime_settings.sync, max_failures=1))
    user_id = await _create_user(db_session, runtime)
    service = ExternalSourceService()
    app_secret = integration_settings.app_secret
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime,
        app_secret=app_secret,
    )
    stopped = await service.record_failure(
        db_session, source_id=view.id, error="offline", runtime=runtime
    )
    assert stopped.enabled is False
    assert stopped.stopped is True

    updated = await service.update(
        db_session,
        user_id=user_id,
        source_id=view.id,
        runtime=runtime,
        app_secret=app_secret,
        enabled=True,
    )
    assert updated.enabled is True
    assert updated.consecutive_failures == 0
    assert updated.last_error is None
    assert updated.stopped is False


async def test_reconcile_creates_local_external_collection(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=integration_settings.app_secret,
    )
    remotes = [
        RemoteCollectionHint(
            href="/dav/cals/work/",
            display_name="Work",
            ctag="ctag-1",
            sync_token="tok-1",
            supports_sync_collection=True,
            components=("VEVENT", "VTODO"),
        ),
        RemoteCollectionHint(
            href="/dav/cals/home/",
            display_name="Home",
            ctag="ctag-2",
            sync_token="should-not-store",
            supports_sync_collection=False,
            components=(),
        ),
    ]
    collections = await service.reconcile_collections(
        db_session,
        user_id=user_id,
        source_id=view.id,
        remotes=remotes,
        runtime=runtime_settings,
    )
    assert len(collections) == 2
    work, home = collections
    assert work.local_collection_id is not None
    assert work.remote_sync_token == "tok-1"
    assert work.remote_ctag == "ctag-1"
    assert home.remote_sync_token is None
    assert home.remote_ctag == "ctag-2"
    _assert_view_has_no_secrets(work)

    local = await CollectionService().get(db_session, work.local_collection_id)
    assert local.slug.startswith(f"external-{view.id}-")
    assert local.source_type == SourceType.EXTERNAL
    assert local.type == CollectionType.CALENDAR
    colored = await CollectionService().update(db_session, local.id, color="#112233")
    assert colored.color == "#112233"

    assert home.local_collection_id is not None
    home_local = await CollectionService().get(db_session, home.local_collection_id)
    assert home_local.supported_components == ["VEVENT", "VTODO"]
    home_local.supported_components = ["VEVENT"]
    await db_session.flush()
    widened = await service.reconcile_collections(
        db_session,
        user_id=user_id,
        source_id=view.id,
        remotes=[
            RemoteCollectionHint(
                href="/dav/cals/home/",
                display_name="Home",
                ctag="ctag-2",
                sync_token=None,
                supports_sync_collection=False,
                components=("VEVENT", "VTODO"),
            )
        ],
        runtime=runtime_settings,
    )
    assert len(widened) == 2
    await db_session.refresh(home_local)
    assert home_local.supported_components == ["VEVENT", "VTODO"]

    renamed = await service.reconcile_collections(
        db_session,
        user_id=user_id,
        source_id=view.id,
        remotes=[
            RemoteCollectionHint(
                href="/dav/cals/work/",
                display_name="Work Calendar",
                ctag="ctag-9",
                sync_token="tok-9",
                supports_sync_collection=True,
                components=("VEVENT",),
            )
        ],
        runtime=runtime_settings,
    )
    assert len(renamed) == 2
    work_again = next(item for item in renamed if item.id == work.id)
    assert work_again.remote_display_name == "Work Calendar"
    assert work_again.enabled is True
    assert work_again.local_collection_id == work.local_collection_id
    work_local = await CollectionService().get(db_session, work.local_collection_id)
    assert work_local.supported_components == ["VEVENT", "VTODO"]


async def test_cross_user_get_owned_is_not_found(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    owner_id = await _create_user(db_session, runtime_settings)
    other_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    view = await service.create(
        db_session,
        user_id=owner_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=integration_settings.app_secret,
    )
    with pytest.raises(NotFoundError):
        await service.get_owned(
            db_session, user_id=other_id, source_id=view.id, runtime=runtime_settings
        )


async def test_soft_delete_unsubscribes_local_calendar(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    view = await service.create(
        db_session,
        user_id=user_id,
        name="Work",
        base_url="https://cal.example/dav/",
        username="dav-user",
        password=_PASSWORD,
        runtime=runtime_settings,
        app_secret=integration_settings.app_secret,
    )
    collections = await service.reconcile_collections(
        db_session,
        user_id=user_id,
        source_id=view.id,
        remotes=[
            RemoteCollectionHint(
                href="/dav/cals/work/",
                display_name="Work",
                ctag="c1",
                sync_token=None,
                supports_sync_collection=False,
                components=("VEVENT",),
            )
        ],
        runtime=runtime_settings,
    )
    local_id = collections[0].local_collection_id
    assert local_id is not None
    mapping_id = collections[0].id

    await service.soft_delete(
        db_session, user_id=user_id, source_id=view.id, runtime=runtime_settings
    )
    with pytest.raises(NotFoundError):
        await service.get_owned(
            db_session, user_id=user_id, source_id=view.id, runtime=runtime_settings
        )
    listed = await service.list_for_user(db_session, user_id=user_id, runtime=runtime_settings)
    assert listed == []

    local = await db_session.get(DavCollection, local_id)
    assert local is not None
    assert local.deleted_at is not None
    mapping = await db_session.get(ExternalCollection, mapping_id)
    assert mapping is not None
    remaining = list(
        (
            await db_session.scalars(
                select(ExternalCollection).where(ExternalCollection.source_id == view.id)
            )
        ).all()
    )
    assert len(remaining) == 1


async def test_create_rejects_empty_name_and_carddav(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    integration_settings: Settings,
) -> None:
    user_id = await _create_user(db_session, runtime_settings)
    service = ExternalSourceService()
    app_secret = integration_settings.app_secret
    with pytest.raises(InvalidPayloadError):
        await service.create(
            db_session,
            user_id=user_id,
            name="   ",
            base_url="https://cal.example/dav/",
            username="dav-user",
            password=_PASSWORD,
            runtime=runtime_settings,
            app_secret=app_secret,
        )
    with pytest.raises(InvalidPayloadError):
        await service.create(
            db_session,
            user_id=user_id,
            name="Contacts",
            base_url="https://cal.example/dav/",
            username="dav-user",
            password=_PASSWORD,
            runtime=runtime_settings,
            app_secret=app_secret,
            kind="carddav",
        )


async def test_resource_repository_external_source_queries(db_session: AsyncSession) -> None:
    repository = ResourceRepository()

    assert await repository.get_by_external_href(db_session, 0, "/missing.ics") is None
    assert (
        await repository.get_by_external_href(
            db_session,
            0,
            "/missing.ics",
            include_deleted=True,
            for_update=True,
        )
        is None
    )
    assert await repository.list_for_external_source(db_session, 0) == []
    assert (
        await repository.list_for_external_source(
            db_session,
            0,
            collection_id=0,
            for_update=True,
        )
        == []
    )
