"""OverlayService._upsert 二次 merge：不连库。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError

from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.service import OverlayService


class _Nested:
    async def __aenter__(self) -> _Nested:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


def _session() -> SimpleNamespace:
    return SimpleNamespace(
        execute=AsyncMock(),
        flush=AsyncMock(),
        refresh=AsyncMock(),
        begin_nested=lambda: _Nested(),
        info={},
    )


@pytest.mark.asyncio
async def test_upsert_patch_second_call_merges_without_add() -> None:
    existing = SimpleNamespace(
        id=1,
        user_id=1,
        collection_id=2,
        uid="u1",
        resource_id=9,
        kind=OverlayKind.PATCH,
        scope=OverlayScope.ALL,
        recurrence_id=None,
        range_start=None,
        patch={"summary": "First"},
        overlay_rev=1,
        created_at=None,
        updated_at=None,
    )
    repo = SimpleNamespace(
        get_window=AsyncMock(return_value=existing),
        next_rev=AsyncMock(return_value=2),
        add=AsyncMock(),
    )
    svc = OverlayService()
    svc._repo = repo  # type: ignore[assignment]

    row = await svc.upsert_patch(
        _session(),  # type: ignore[arg-type]
        1,
        collection_id=2,
        uid="u1",
        patch={"summary": "Second", "location": "B"},
        resource_id=9,
        component_type="VEVENT",
    )
    assert row.patch == {"summary": "Second", "location": "B"}
    assert row.overlay_rev == 2
    assert repo.add.await_count == 0


@pytest.mark.asyncio
async def test_upsert_patch_tolerates_none_existing_patch() -> None:
    existing = SimpleNamespace(
        id=1,
        user_id=1,
        collection_id=2,
        uid="u1",
        resource_id=9,
        kind=OverlayKind.PATCH,
        scope=OverlayScope.ALL,
        recurrence_id=None,
        range_start=None,
        patch=None,
        overlay_rev=1,
        created_at=None,
        updated_at=None,
    )
    repo = SimpleNamespace(
        get_window=AsyncMock(return_value=existing),
        next_rev=AsyncMock(return_value=2),
        add=AsyncMock(),
    )
    svc = OverlayService()
    svc._repo = repo  # type: ignore[assignment]

    row = await svc.upsert_patch(
        _session(),  # type: ignore[arg-type]
        1,
        collection_id=2,
        uid="u1",
        patch={"summary": "Only"},
        resource_id=9,
        component_type="VEVENT",
    )
    assert row.patch == {"summary": "Only"}


@pytest.mark.asyncio
async def test_upsert_patch_retries_merge_on_integrity_error() -> None:
    existing = SimpleNamespace(
        id=1,
        user_id=1,
        collection_id=2,
        uid="u1",
        resource_id=9,
        kind=OverlayKind.PATCH,
        scope=OverlayScope.ALL,
        recurrence_id=None,
        range_start=None,
        patch={"summary": "First"},
        overlay_rev=1,
        created_at=None,
        updated_at=None,
    )
    repo = SimpleNamespace(
        get_window=AsyncMock(side_effect=[None, existing]),
        next_rev=AsyncMock(side_effect=[2, 3]),
        add=AsyncMock(side_effect=IntegrityError("stmt", {}, Exception("uq"))),
    )
    svc = OverlayService()
    svc._repo = repo  # type: ignore[assignment]

    row = await svc.upsert_patch(
        _session(),  # type: ignore[arg-type]
        1,
        collection_id=2,
        uid="u1",
        patch={"summary": "After race"},
        resource_id=9,
        component_type="VEVENT",
    )
    assert row.patch == {"summary": "After race"}
    assert row.overlay_rev == 3
