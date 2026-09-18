"""覆盖层 apply：字段赢、隐藏仍在、重复窗口。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.apply import apply_component, apply_occurrences
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayRow
from meridian.formats.ical.structure import CalComponent, CalProp

pytestmark = pytest.mark.unit

_TZ = UTC
_T0 = datetime(2026, 9, 18, 9, 0, tzinfo=_TZ)
_T1 = _T0 + timedelta(hours=1)
_T2 = _T0 + timedelta(days=7)
_T3 = _T2 + timedelta(hours=1)
_WINDOW_START = datetime(2026, 9, 1, tzinfo=_TZ)
_WINDOW_END = datetime(2026, 10, 1, tzinfo=_TZ)


def _occ(
    *,
    uid: str = "event-1",
    recurrence_id: str | None = "20260918T090000Z",
    start: datetime = _T0,
    end: datetime = _T1,
    summary: str = "原文",
    location: str | None = "教室",
    etag: str = '"abc"',
) -> OverlayOccurrenceIn:
    return OverlayOccurrenceIn(
        collection_id=1,
        uid=uid,
        resource_id=10,
        recurrence_id=recurrence_id,
        instance_start=start,
        instance_end=end,
        summary=summary,
        location=location,
        status="CONFIRMED",
        etag=etag,
        component_type="VEVENT",
    )


def _row(
    *,
    kind: OverlayKind = OverlayKind.PATCH,
    scope: OverlayScope = OverlayScope.ALL,
    recurrence_id: str | None = None,
    range_start: datetime | None = None,
    patch: dict[str, object] | None = None,
    overlay_rev: int = 1,
    uid: str = "event-1",
    id_: int = 1,
) -> OverlayRow:
    return OverlayRow(
        id=id_,
        collection_id=1,
        uid=uid,
        resource_id=10,
        kind=kind,
        scope=scope,
        recurrence_id=recurrence_id,
        range_start=range_start,
        patch=patch or {},
        overlay_rev=overlay_rev,
    )


def test_patch_fields_win_after_original_updates() -> None:
    original = _occ(summary="同步后的新标题", location="新地点")
    rows = [_row(patch={"summary": "覆盖标题"})]
    out = apply_occurrences([original], rows, start=_WINDOW_START, end=_WINDOW_END)
    assert len(out) == 1
    assert out[0].summary == "覆盖标题"
    assert out[0].location == "新地点"
    assert out[0].overlay == "patch"
    assert out[0].view_etag != original.etag


def test_hide_stays_in_list() -> None:
    original = _occ()
    rows = [_row(kind=OverlayKind.HIDE, id_=2, overlay_rev=2)]
    out = apply_occurrences([original], rows, start=_WINDOW_START, end=_WINDOW_END)
    assert len(out) == 1
    assert out[0].overlay == "hide"
    assert out[0].summary == "原文"


def test_add_without_original_uid() -> None:
    add_start = datetime(2026, 9, 20, 10, 0, tzinfo=_TZ)
    rows = [
        _row(
            kind=OverlayKind.ADD,
            uid="added-1",
            patch={
                "summary": "本地加的课",
                "dtstart": add_start.isoformat(),
                "dtend": (add_start + timedelta(hours=1)).isoformat(),
                "component_type": "VEVENT",
            },
            id_=3,
        )
    ]
    out = apply_occurrences([], rows, start=_WINDOW_START, end=_WINDOW_END)
    assert len(out) == 1
    assert out[0].overlay == "add"
    assert out[0].uid == "added-1"
    assert out[0].summary == "本地加的课"


def test_hide_on_overlay_add_still_lists_the_instance() -> None:
    """DELETE overlay-add 若走 hide，列表会浅色残留；必须 clear 整行 sidecar。"""
    add_start = datetime(2026, 9, 20, 10, 0, tzinfo=_TZ)
    rows = [
        _row(
            kind=OverlayKind.ADD,
            uid="added-1",
            patch={
                "summary": "本地加的课",
                "dtstart": add_start.isoformat(),
                "dtend": (add_start + timedelta(hours=1)).isoformat(),
                "component_type": "VEVENT",
            },
            id_=3,
        ),
        _row(kind=OverlayKind.HIDE, uid="added-1", id_=4, overlay_rev=2),
    ]
    out = apply_occurrences([], rows, start=_WINDOW_START, end=_WINDOW_END)
    assert len(out) == 1
    assert out[0].overlay == "hide"
    assert out[0].uid == "added-1"


def test_this_does_not_affect_other_instances() -> None:
    first = _occ(recurrence_id="a")
    second = _occ(recurrence_id="b", start=_T2, end=_T3)
    rows = [
        _row(
            scope=OverlayScope.THIS,
            recurrence_id="a",
            patch={"summary": "只改这次"},
        )
    ]
    out = apply_occurrences([first, second], rows, start=_WINDOW_START, end=_WINDOW_END)
    by_rid = {item.recurrence_id: item for item in out}
    assert by_rid["a"].summary == "只改这次"
    assert by_rid["b"].summary == "原文"
    assert by_rid["b"].overlay == "none"


def test_this_and_future_skips_past_instances() -> None:
    past = _occ(recurrence_id="past")
    future = _occ(recurrence_id="future", start=_T2, end=_T3)
    rows = [
        _row(
            scope=OverlayScope.THIS_AND_FUTURE,
            range_start=_T2,
            patch={"summary": "从此往后"},
        )
    ]
    out = apply_occurrences([past, future], rows, start=_WINDOW_START, end=_WINDOW_END)
    by_rid = {item.recurrence_id: item for item in out}
    assert by_rid["past"].summary == "原文"
    assert by_rid["past"].overlay == "none"
    assert by_rid["future"].summary == "从此往后"


def test_all_covers_series() -> None:
    first = _occ(recurrence_id="a")
    second = _occ(recurrence_id="b", start=_T2, end=_T3)
    rows = [_row(scope=OverlayScope.ALL, patch={"summary": "整系列"})]
    out = apply_occurrences([first, second], rows, start=_WINDOW_START, end=_WINDOW_END)
    assert {item.summary for item in out} == {"整系列"}


def test_clear_is_empty_rows() -> None:
    original = _occ(summary="覆盖过")
    out = apply_occurrences([original], [], start=_WINDOW_START, end=_WINDOW_END)
    assert out[0].overlay == "none"
    assert out[0].summary == "覆盖过"
    assert out[0].view_etag == original.etag


def test_apply_component_keeps_unknown_props() -> None:
    component = CalComponent(
        name="VEVENT",
        props=[
            CalProp("SUMMARY", (), "原文"),
            CalProp("X-FOO", (), "keep-me"),
        ],
    )
    patched = apply_component(component, {"summary": "覆盖"})
    assert patched.text("SUMMARY") == "覆盖"
    assert patched.text("X-FOO") == "keep-me"
    assert component.text("SUMMARY") == "原文"
