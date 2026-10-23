"""待办列表游标：有日期段与无日期段、旧格式兼容。"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from meridian.api.pagination import encode_cursor
from meridian.api.v1._serializers import (
    _encode_occ_cursor,
    _is_completed_occurrence,
    _occ_cursor_mark,
    _occ_key,
)
from meridian.core.errors import InvalidPayloadError

pytestmark = pytest.mark.unit

_TZ = ZoneInfo("UTC")


def _dated(resource_id: int, start: str, *, recurrence_id: str | None = None) -> SimpleNamespace:
    instant = datetime.fromisoformat(start).replace(tzinfo=_TZ)
    return SimpleNamespace(
        resource_id=resource_id,
        recurrence_id=recurrence_id,
        instance_start=instant,
        instance_end=instant,
    )


def _undated(resource_id: int) -> SimpleNamespace:
    return SimpleNamespace(
        resource_id=resource_id,
        recurrence_id=None,
        instance_start=None,
        instance_end=None,
    )


def test_occ_key_sorts_dated_before_undated() -> None:
    early = _dated(9, "2026-06-10T00:00:00")
    late = _dated(1, "2026-06-11T00:00:00")
    inbox = _undated(3)
    later_inbox = _undated(8)
    ordered = sorted([later_inbox, late, inbox, early], key=_occ_key)
    assert [row.resource_id for row in ordered] == [9, 1, 3, 8]


def test_old_dated_cursor_still_decodes() -> None:
    row = _dated(4, "2026-06-10T00:00:00", recurrence_id="r1")
    token = encode_cursor(
        {
            "t": row.instance_start.isoformat(),
            "r": row.resource_id,
            "i": row.recurrence_id,
        }
    )
    from meridian.api.pagination import decode_cursor

    mark = _occ_cursor_mark(decode_cursor(token) or {})
    assert _occ_key(row) == mark
    assert _occ_key(_dated(4, "2026-06-10T00:00:01")) > mark
    assert _occ_key(_undated(1)) > mark


def test_undated_cursor_skips_all_dated_and_prior_undated() -> None:
    token = _encode_occ_cursor(_undated(5))
    from meridian.api.pagination import decode_cursor

    mark = _occ_cursor_mark(decode_cursor(token) or {})
    assert _occ_key(_dated(99, "2026-12-31T00:00:00")) < mark
    assert _occ_key(_undated(5)) == mark
    assert _occ_key(_undated(6)) > mark
    assert _occ_key(_undated(4)) < mark


def test_occ_cursor_mark_rejects_garbage_payload() -> None:
    with pytest.raises(InvalidPayloadError, match="非法 cursor"):
        _occ_cursor_mark({"t": "not-a-datetime", "r": 1})
    with pytest.raises(InvalidPayloadError, match="非法 cursor"):
        _occ_cursor_mark({"u": True})
    with pytest.raises(InvalidPayloadError, match="非法 cursor"):
        _occ_cursor_mark({"r": 1})


def test_completed_occurrence_detects_status_and_percent_from_both_views() -> None:
    assert _is_completed_occurrence(SimpleNamespace(status="COMPLETED"), None)
    assert _is_completed_occurrence(SimpleNamespace(status=None), {"percent_complete": 100})
    assert not _is_completed_occurrence(SimpleNamespace(status="NEEDS-ACTION"), None)
