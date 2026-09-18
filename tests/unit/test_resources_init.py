"""ResourceService 懒加载，避免循环导入。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PreconditionFailedError,
    ReadOnlyCollectionError,
)
from meridian.db.types import ActorType, ChangeSource, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import (
    ResourceService,
    _check_match,
    _check_put_preconditions,
    _CollectionSnap,
    queue_live_notify,
)

pytestmark = pytest.mark.unit


def _session() -> AsyncSession:
    return cast(AsyncSession, SimpleNamespace())


def test_resource_service_lazy_export() -> None:
    from meridian.domain.resources import ResourceService as Lazy
    from meridian.domain.resources.service import ResourceService as Direct

    assert Lazy is Direct


def test_unknown_export_raises() -> None:
    import meridian.domain.resources as resources

    with pytest.raises(AttributeError, match="no attribute"):
        resources.__getattr__("NotAThing")


def test_check_match_and_readonly_collection(runtime_settings: RuntimeSettings) -> None:
    _check_match("abc", None)
    _check_match("abc", "*")
    with pytest.raises(PreconditionFailedError):
        _check_match("abc", "zzz")
    queue_live_notify(SimpleNamespace(info={}), 1)  # type: ignore[arg-type]
    service = ResourceService(runtime_settings)
    local = _CollectionSnap(
        id=1,
        user_id=1,
        type="calendar",
        source_type=SourceType.LOCAL,
        supported_components=("VEVENT",),
    )
    service._assert_write_allowed(local, WriteMeta())
    overlay = _CollectionSnap(
        id=2,
        user_id=1,
        type="calendar",
        source_type=SourceType.EXTERNAL,
        supported_components=("VEVENT",),
    )
    with pytest.raises(ReadOnlyCollectionError):
        service._assert_write_allowed(overlay, WriteMeta())
    service._assert_write_allowed(
        overlay,
        WriteMeta(actor_type=ActorType.EXTERNAL, source=ChangeSource.SYNC),
    )
    generated = _CollectionSnap(
        id=3,
        user_id=1,
        type="calendar",
        source_type=SourceType.GENERATED,
        supported_components=("VEVENT",),
    )
    service._assert_write_allowed(
        generated,
        WriteMeta(actor_type=ActorType.SYSTEM, source=ChangeSource.JOB),
    )
    service._queue_registered_hooks(
        SimpleNamespace(info={}),  # type: ignore[arg-type]
        user_id=1,
        component_type="UNKNOWN",
    )


async def test_get_missing_and_deleted(runtime_settings: RuntimeSettings) -> None:
    service = ResourceService(runtime_settings)

    class MissingRepo:
        async def get(self, session: object, resource_id: int) -> None:
            return None

    service._repo = MissingRepo()  # type: ignore[assignment]
    with pytest.raises(NotFoundError):
        await service.get(_session(), 1)
    with pytest.raises(NotFoundError):
        await service.get_owned(_session(), 1, 1)

    class DeletedRepo:
        async def get(self, session: object, resource_id: int) -> object:
            return SimpleNamespace(deleted_at=object(), collection_id=9)

    service._repo = DeletedRepo()  # type: ignore[assignment]
    with pytest.raises(NotFoundError):
        await service.get(_session(), 1, include_deleted=False)
    with pytest.raises(NotFoundError):
        await service.get_owned(_session(), 1, 1, include_deleted=False)


async def test_get_owned_by_uid_empty_and_conflict(runtime_settings: RuntimeSettings) -> None:
    service = ResourceService(runtime_settings)

    class EmptyRepo:
        async def get_live_by_uid_for_user(self, *args: object, **kwargs: object) -> list[object]:
            return []

    service._repo = EmptyRepo()  # type: ignore[assignment]
    with pytest.raises(NotFoundError):
        await service.get_owned_by_uid(_session(), 1, "uid")

    class TwinRepo:
        async def get_live_by_uid_for_user(self, *args: object, **kwargs: object) -> list[object]:
            return [SimpleNamespace(id=1), SimpleNamespace(id=2)]

    service._repo = TwinRepo()  # type: ignore[assignment]
    with pytest.raises(ConflictError):
        await service.get_owned_by_uid(_session(), 1, "uid")


async def test_put_rejects_href_and_preconditions(runtime_settings: RuntimeSettings) -> None:
    service = ResourceService(runtime_settings)
    with pytest.raises(InvalidPayloadError, match="href"):
        await service.put(_session(), collection_id=1, href="a/b", raw_data=b"x")
    with pytest.raises(PreconditionFailedError):
        _check_put_preconditions(live=True, current_etag="a", if_match=None, if_none_match="*")
    with pytest.raises(PreconditionFailedError):
        _check_put_preconditions(live=False, current_etag=None, if_match="a", if_none_match=None)
    with pytest.raises(PreconditionFailedError):
        _check_put_preconditions(live=True, current_etag="a", if_match="b", if_none_match=None)
    _check_put_preconditions(live=True, current_etag="a", if_match="*", if_none_match=None)
