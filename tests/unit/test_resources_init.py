"""ResourceService 懒加载，避免循环导入。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from meridian.core.errors import PreconditionFailedError, ReadOnlyCollectionError
from meridian.db.types import ActorType, ChangeSource, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import (
    ResourceService,
    _check_match,
    _CollectionSnap,
    queue_live_notify,
)

pytestmark = pytest.mark.unit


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
