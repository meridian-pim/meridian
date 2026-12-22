"""只读日历导出走 OverlayService 合成；不连库。"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from meridian.db.types import CollectionType, ComponentType, OverlayKind, OverlayScope, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.imex.service import ImportExportService
from meridian.domain.overlay.schemas import OverlayRow, OverlayView
from meridian.domain.overlay.service import OverlayService

pytestmark = pytest.mark.unit

_UID = "fixture-uid"
_ORIGINAL_SUMMARY = "原文标题"
_PATCHED_SUMMARY = "覆盖后标题"
_ADD_UID = "overlay-add-uid"
_RAW = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "PRODID:-//Meridian//Export//EN\r\n"
    "BEGIN:VEVENT\r\n"
    f"UID:{_UID}\r\n"
    "DTSTART:20260918T010000Z\r\n"
    "DTEND:20260918T020000Z\r\n"
    f"SUMMARY:{_ORIGINAL_SUMMARY}\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def _overlay_row(
    *,
    kind: OverlayKind,
    uid: str = _UID,
    patch: dict[str, object] | None = None,
    overlay_rev: int = 3,
) -> OverlayRow:
    return OverlayRow(
        id=1,
        collection_id=9,
        uid=uid,
        resource_id=1,
        kind=kind,
        scope=OverlayScope.ALL,
        recurrence_id=None,
        range_start=None,
        patch=patch or {},
        overlay_rev=overlay_rev,
        updated_at=datetime(2026, 9, 18, 3, 0, tzinfo=UTC),
    )


def _collection(*, source_type: str, collection_id: int = 9) -> SimpleNamespace:
    return SimpleNamespace(
        id=collection_id,
        type=CollectionType.CALENDAR,
        source_type=source_type,
        sync_seq=11,
    )


def _resource(*, raw: str = _RAW, uid: str = _UID) -> SimpleNamespace:
    return SimpleNamespace(
        uid=uid,
        raw_data=raw,
        component_type=ComponentType.VEVENT,
        href=f"{uid}.ics",
    )


def _bind_overlay(service: ImportExportService, rows_by_uid: dict[str, list[OverlayRow]]) -> None:
    overlay = OverlayService()

    async def view_for_uid(
        _session: object, _user_id: int, _collection_id: int, uid: str
    ) -> OverlayView:
        rows = rows_by_uid.get(uid, [])
        return OverlayView(rows, max((row.overlay_rev for row in rows), default=0))

    async def list_adds_for_collection(
        _session: object, _user_id: int, _collection_id: int
    ) -> list[OverlayRow]:
        found: list[OverlayRow] = []
        for rows in rows_by_uid.values():
            found.extend(row for row in rows if row.kind == OverlayKind.ADD)
        return found

    overlay.view_for_uid = view_for_uid  # type: ignore[method-assign,assignment]
    overlay.list_adds_for_collection = list_adds_for_collection  # type: ignore[method-assign,assignment]
    service._overlay = overlay


def _service(
    *,
    source_type: str,
    live: list[Any],
    rows_by_uid: dict[str, list[OverlayRow]] | None = None,
) -> ImportExportService:
    service = ImportExportService(RuntimeSettings.defaults())
    collection = _collection(source_type=source_type)
    get_owned = AsyncMock(return_value=collection)
    put = AsyncMock(side_effect=AssertionError("export must not put"))
    service._collections.get_owned = get_owned  # type: ignore[method-assign]
    service._repo.list_live = AsyncMock(return_value=live)  # type: ignore[method-assign]
    service._resources.put = put  # type: ignore[method-assign]
    _bind_overlay(service, rows_by_uid or {})
    return service


async def test_readonly_export_matches_synthesize_raw_and_leaves_raw_data() -> None:
    resource = _resource()
    original = resource.raw_data
    patch = _overlay_row(kind=OverlayKind.PATCH, patch={"summary": _PATCHED_SUMMARY})
    service = _service(
        source_type=SourceType.EXTERNAL,
        live=[resource],
        rows_by_uid={_UID: [patch]},
    )
    owned = service._collections.get_owned
    assert isinstance(owned, AsyncMock)
    collection = owned.return_value
    expected, _rev = await service._overlay.synthesize_raw(
        object(),  # type: ignore[arg-type]
        1,
        9,
        _UID,
        original,
        default_tzid="UTC",
    )

    exported = await service.export_calendar(object(), 1, 9, default_tzid="UTC")  # type: ignore[arg-type]

    assert exported == expected.encode("utf-8")
    assert _PATCHED_SUMMARY.encode() in exported
    assert _ORIGINAL_SUMMARY.encode() not in exported
    assert resource.raw_data == original
    assert collection.sync_seq == 11
    put = service._resources.put
    assert isinstance(put, AsyncMock)
    put.assert_not_called()


async def test_local_export_concatenates_raw_and_ignores_overlay() -> None:
    resource = _resource()
    patch = _overlay_row(kind=OverlayKind.PATCH, patch={"summary": _PATCHED_SUMMARY})
    service = _service(
        source_type=SourceType.LOCAL,
        live=[resource],
        rows_by_uid={_UID: [patch]},
    )

    exported = await service.export_calendar(object(), 1, 9, default_tzid="UTC")  # type: ignore[arg-type]

    assert exported == _RAW.encode()
    assert _ORIGINAL_SUMMARY.encode() in exported
    assert _PATCHED_SUMMARY.encode() not in exported
    assert resource.raw_data == _RAW


async def test_readonly_export_includes_overlay_add_from_synthesize_add() -> None:
    resource = _resource()
    add = _overlay_row(
        kind=OverlayKind.ADD,
        uid=_ADD_UID,
        patch={
            "summary": "覆盖层新增",
            "dtstart": "2026-09-18T04:00:00+00:00",
            "time_type": "utc",
            "component_type": "VEVENT",
        },
        overlay_rev=4,
    )
    service = _service(
        source_type=SourceType.GENERATED,
        live=[resource],
        rows_by_uid={_UID: [], _ADD_UID: [add]},
    )
    expected_add, _rev = await service._overlay.synthesize_add(
        object(),  # type: ignore[arg-type]
        1,
        add,
        default_tzid="UTC",
    )

    exported = await service.export_calendar(object(), 1, 9, default_tzid="UTC")  # type: ignore[arg-type]

    assert _ORIGINAL_SUMMARY.encode() in exported
    assert b"UID:overlay-add-uid" in exported
    assert "覆盖层新增".encode() in exported
    assert b"UID:overlay-add-uid" in expected_add.encode("utf-8")
    assert "覆盖层新增".encode() in expected_add.encode("utf-8")
    assert resource.raw_data == _RAW


async def test_readonly_hide_exports_unexpanded_component_without_cancelled() -> None:
    resource = _resource()
    hide = _overlay_row(kind=OverlayKind.HIDE)
    patch = _overlay_row(kind=OverlayKind.PATCH, patch={"summary": _PATCHED_SUMMARY}, overlay_rev=5)
    service = _service(
        source_type=SourceType.EXTERNAL,
        live=[resource],
        rows_by_uid={_UID: [hide, patch]},
    )
    expected, _rev = await service._overlay.synthesize_raw(
        object(),  # type: ignore[arg-type]
        1,
        9,
        _UID,
        resource.raw_data,
        default_tzid="UTC",
    )

    exported = await service.export_calendar(object(), 1, 9, default_tzid="UTC")  # type: ignore[arg-type]

    assert exported == expected.encode("utf-8")
    assert f"UID:{_UID}".encode() in exported
    assert _PATCHED_SUMMARY.encode() in exported
    assert b"STATUS:CANCELLED" not in exported
    assert b"CANCELLED" not in exported
    assert resource.raw_data == _RAW
    assert b"STATUS:CANCELLED" not in resource.raw_data.encode()
