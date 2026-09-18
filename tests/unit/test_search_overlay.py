"""搜索命中叠覆盖层：合成字段过滤、hide 标记、overlay-add。不连库。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from sqlalchemy.dialects import postgresql

from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.apply import apply_occurrences
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayOccurrenceOut, OverlayRow
from meridian.domain.search.overlay import (
    bind_overlay_to_hit,
    merge_search_hits_with_overlay,
    occurrence_to_add_hit,
)
from meridian.domain.search.repository import SearchRepository
from meridian.domain.search.schemas import (
    KIND_EVENT,
    SearchHit,
    SearchQuery,
    build_search_query,
    search_hit_public_id,
)
from meridian.mcp.serialize import search_hit_summary

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 9, 18, 3, 0, tzinfo=UTC)
_START = datetime(2026, 9, 18, 9, 0, tzinfo=UTC)
_END = _START + timedelta(hours=1)
_WINDOW_START = datetime(2026, 9, 1, tzinfo=UTC)
_WINDOW_END = datetime(2026, 10, 1, tzinfo=UTC)


def _params(
    *,
    query: str | None = "覆盖标题",
    kinds: set[str] | None = None,
    status: str | None = None,
    apply_overlay: bool = True,
    calendars: list[int] | None = None,
    source: str | None = None,
    cursor: dict[str, object] | None = None,
) -> SearchQuery:
    return build_search_query(
        user_id=1,
        query=query,
        kinds=kinds or {KIND_EVENT},
        start=None,
        end=None,
        calendars=calendars,
        addressbooks=None,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        status=status,
        priority=None,
        source=source,
        limit=20,
        cursor=cursor,
        now=_NOW,
        phone_suffix_digits=8,
        apply_overlay=apply_overlay,
    )


def _hit(
    *,
    summary: str = "原文标题",
    source_type: str = "external",
    resource_id: int = 10,
    uid: str = "evt-1",
    collection_id: int = 2,
    extra: dict[str, object] | None = None,
    kind: str = KIND_EVENT,
    overlay: str = "none",
    overlay_hidden: bool | None = None,
    instance_start: datetime | None = _START,
    score: float = 1.2,
) -> SearchHit:
    payload: dict[str, object] = {"status": "CONFIRMED", "source_type": source_type}
    if extra:
        payload.update(extra)
    hidden = overlay == "hide" if overlay_hidden is None else overlay_hidden
    return SearchHit(
        kind=kind,
        resource_id=resource_id,
        collection_id=collection_id,
        uid=uid,
        summary=summary,
        snippet=summary,
        score=score,
        instance_start=instance_start,
        extra=payload,
        overlay=overlay,  # type: ignore[arg-type]
        overlay_hidden=hidden,
    )


def _row(
    *,
    kind: OverlayKind = OverlayKind.PATCH,
    patch: dict[str, object] | None = None,
    uid: str = "evt-1",
    id_: int = 1,
    overlay_rev: int = 1,
) -> OverlayRow:
    return OverlayRow(
        id=id_,
        collection_id=2,
        uid=uid,
        resource_id=10 if kind != OverlayKind.ADD else None,
        kind=kind,
        scope=OverlayScope.ALL,
        recurrence_id=None,
        range_start=None,
        patch=patch or {},
        overlay_rev=overlay_rev,
    )


def _applied(hits: list[SearchHit], rows: list[OverlayRow]) -> list[OverlayOccurrenceOut]:
    inputs: list[OverlayOccurrenceIn] = []
    for hit in hits:
        start = hit.instance_start or _START
        inputs.append(
            OverlayOccurrenceIn(
                collection_id=hit.collection_id,
                uid=hit.uid or "",
                resource_id=hit.resource_id,
                recurrence_id=None,
                instance_start=start,
                instance_end=start + timedelta(hours=1),
                summary=hit.summary,
                status=str(hit.extra["status"]) if "status" in hit.extra else None,
                component_type="VEVENT",
            )
        )
    return apply_occurrences(inputs, rows, start=_WINDOW_START, end=_WINDOW_END)


def test_patched_title_kept_old_title_dropped() -> None:
    original = _hit()
    rows = [_row(patch={"summary": "覆盖标题"})]
    applied = _applied([original], rows)
    params = _params(query="覆盖标题")
    found = merge_search_hits_with_overlay(
        [original],
        applied,
        params,
        overlay_collection_ids={2},
        source_types={2: "external"},
    )
    assert len(found) == 1
    assert found[0].summary == "覆盖标题"
    assert found[0].overlay == "patch"
    assert found[0].overlay_hidden is False

    stale = merge_search_hits_with_overlay(
        [original],
        applied,
        _params(query="原文标题"),
        overlay_collection_ids={2},
        source_types={2: "external"},
    )
    assert stale == []


def test_hide_stays_with_marker() -> None:
    original = _hit()
    rows = [_row(kind=OverlayKind.HIDE, id_=2, overlay_rev=2)]
    applied = _applied([original], rows)
    found = merge_search_hits_with_overlay(
        [original],
        applied,
        _params(query="原文标题"),
        overlay_collection_ids={2},
        source_types={2: "external"},
    )
    assert len(found) == 1
    assert found[0].overlay == "hide"
    assert found[0].overlay_hidden is True
    assert found[0].summary == "原文标题"


def test_overlay_add_matches_patched_summary() -> None:
    add_start = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)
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
    applied = apply_occurrences([], rows, start=_WINDOW_START, end=_WINDOW_END)
    found = merge_search_hits_with_overlay(
        [],
        applied,
        _params(query="本地加的课"),
        overlay_collection_ids={2},
        source_types={2: "external"},
    )
    assert len(found) == 1
    assert found[0].overlay == "add"
    assert found[0].summary == "本地加的课"
    assert found[0].uid == "added-1"
    assert search_hit_public_id(found[0]) == "uid:added-1"


def test_local_hits_unchanged() -> None:
    local = _hit(source_type="local", collection_id=1, resource_id=4, uid="local-1")
    rows = [_row(patch={"summary": "覆盖标题"}, uid="local-1")]
    applied = _applied([local], rows)
    found = merge_search_hits_with_overlay(
        [local],
        applied,
        _params(query="原文标题"),
        overlay_collection_ids=set(),
        source_types={},
    )
    assert len(found) == 1
    assert found[0].summary == "原文标题"
    assert found[0].overlay == "none"
    assert found[0].overlay_hidden is False


def test_bind_replaces_view_fields() -> None:
    original = _hit()
    rows = [_row(patch={"summary": "覆盖标题", "status": "TENTATIVE"})]
    applied = _applied([original], rows)[0]
    bound = bind_overlay_to_hit(original, applied)
    assert bound.summary == "覆盖标题"
    assert bound.snippet == "覆盖标题"
    assert bound.extra["status"] == "TENTATIVE"
    assert bound.overlay == "patch"


def test_search_hit_summary_includes_overlay_markers() -> None:
    hit = _hit(overlay="hide", overlay_hidden=True)
    body = search_hit_summary(hit, "UTC")
    assert body["overlay"] == "hide"
    assert body["overlay_hidden"] is True
    assert body["id"] == 10
    add = occurrence_to_add_hit(
        apply_occurrences(
            [],
            [
                _row(
                    kind=OverlayKind.ADD,
                    uid="added-1",
                    patch={
                        "summary": "加一项",
                        "dtstart": _START.isoformat(),
                        "component_type": "VEVENT",
                    },
                )
            ],
            start=_WINDOW_START,
            end=_WINDOW_END,
        )[0],
        _params(query="加一项"),
        source_type="external",
    )
    add_body = search_hit_summary(add, "UTC")
    assert add_body["id"] == "uid:added-1"
    assert add_body["overlay"] == "add"


def test_calendar_keyword_sql_includes_overlay_patch() -> None:
    params = _params(query="覆盖标题")
    stmt = SearchRepository().calendar_select(params, KIND_EVENT)
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    compiled = str(cast(Any, stmt).compile(dialect=dialect, compile_kwargs={"literal_binds": True}))
    assert "calendar_overlays" in compiled
    assert "覆盖标题" in compiled
    original = _params(query="覆盖标题", apply_overlay=False)
    raw = str(
        cast(Any, SearchRepository().calendar_select(original, KIND_EVENT)).compile(
            dialect=dialect, compile_kwargs={"literal_binds": True}
        )
    )
    assert "calendar_overlays" not in raw
