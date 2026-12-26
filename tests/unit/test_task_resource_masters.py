"""Bounded All task listing supplements the rolling occurrence window by resource."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from meridian.api.pagination import decode_cursor
from meridian.api.v1._serializers import _encode_occ_cursor, _occ_cursor_mark, _occ_key
from meridian.domain.tasks.service import TaskService

pytestmark = pytest.mark.unit


def _resource(
    resource_id: int,
    *,
    start: datetime | None,
    due: datetime | None = None,
    is_all_day: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        resource_id=resource_id,
        collection_id=8,
        dtstart_utc=start,
        dtend_utc=None,
        is_all_day=is_all_day,
        due_utc=due,
        summary=f"task {resource_id}",
        description=None,
        location=None,
        status="NEEDS-ACTION",
        percent_complete=0,
        priority=None,
        uid=f"uid-{resource_id}",
        etag='"etag"',
    )


async def test_resource_master_page_uses_one_master_marker_without_expansion() -> None:
    anchor = datetime(2040, 1, 1, tzinfo=UTC)
    rows = [_resource(3, start=anchor, is_all_day=True)]
    result = SimpleNamespace(all=lambda: rows)
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    service = TaskService(cast(Any, SimpleNamespace()))

    items = await service._overlay_resource_masters(
        cast(Any, session),
        12,
        [8],
        represented_ids=set(),
        start=datetime(2026, 1, 1, tzinfo=UTC),
        end=datetime(2027, 1, 1, tzinfo=UTC),
        apply_overlay=False,
    )

    assert len(items) == 1
    assert items[0].resource_id == 3
    assert items[0].instance_start == anchor
    assert items[0].instance_end == anchor
    assert items[0].recurrence_id is None
    assert items[0].is_all_day is True
    cursor = decode_cursor(_encode_occ_cursor(items[0]))
    assert cursor is not None
    assert _occ_cursor_mark(cursor) == _occ_key(items[0])
    session.execute.assert_awaited_once()


async def test_resource_master_uses_due_and_skips_undated_or_already_represented() -> None:
    due = datetime(2001, 2, 3, tzinfo=UTC)
    rows = [_resource(2, start=None, due=due), _resource(3, start=None)]
    result = SimpleNamespace(all=lambda: rows)
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    service = TaskService(cast(Any, SimpleNamespace()))

    items = await service._overlay_resource_masters(
        cast(Any, session),
        12,
        [8],
        represented_ids={1},
        start=datetime(2026, 1, 1, tzinfo=UTC),
        end=datetime(2027, 1, 1, tzinfo=UTC),
        apply_overlay=False,
    )

    # Already represented resources are filtered by the resource query; truly undated
    # resources are supplied by the separate undated path.
    assert len(items) == 1
    assert items[0].resource_id == 2
    assert items[0].instance_start == due
    assert items[0].is_all_day is False
