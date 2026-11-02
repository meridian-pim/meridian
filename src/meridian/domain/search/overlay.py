"""搜索命中叠覆盖层。不写 calendar_index；sidecar 只用 ILIKE / 字段赢。"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection
from meridian.db.types import CollectionType, SourceType
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayOccurrenceOut
from meridian.domain.overlay.service import OverlayService
from meridian.domain.search.schemas import (
    KIND_EVENT,
    KIND_TASK,
    RECENCY_HALFLIFE_DAYS,
    TYPE_WEIGHT,
    W_RECENCY,
    W_TYPE,
    SearchHit,
    SearchQuery,
)

_CALENDAR_KINDS = frozenset({KIND_EVENT, KIND_TASK})
_SENTINEL_START = datetime(1970, 1, 1, tzinfo=UTC)
_FAR_END = datetime(2100, 1, 1, tzinfo=UTC)


def is_local_hit(hit: SearchHit) -> bool:
    return hit.extra.get("source_type") == SourceType.LOCAL


def overlay_search_window(params: SearchQuery) -> tuple[datetime, datetime]:
    return (params.start or _SENTINEL_START, params.end or _FAR_END)


def search_hit_to_occurrence(hit: SearchHit) -> OverlayOccurrenceIn | None:
    if hit.uid is None:
        return None
    start = hit.instance_start or _SENTINEL_START
    extra = hit.extra
    status = extra.get("status")
    raw_priority = extra.get("priority")
    priority = (
        raw_priority
        if isinstance(raw_priority, int) and not isinstance(raw_priority, bool)
        else None
    )
    return OverlayOccurrenceIn(
        collection_id=hit.collection_id,
        uid=hit.uid,
        resource_id=hit.resource_id,
        recurrence_id=None,
        instance_start=start,
        instance_end=start,
        summary=hit.summary,
        status=status if isinstance(status, str) else None,
        priority=priority,
        component_type="VTODO" if hit.kind == KIND_TASK else "VEVENT",
    )


def bind_overlay_to_hit(hit: SearchHit, applied: OverlayOccurrenceOut) -> SearchHit:
    extra = dict(hit.extra)
    if applied.status is not None:
        extra["status"] = applied.status
    elif "status" in applied.patch:
        extra.pop("status", None)
    if applied.priority is not None:
        extra["priority"] = int(applied.priority)
    elif "priority" in applied.patch:
        extra.pop("priority", None)
    summary = applied.summary
    snippet = hit.snippet
    if summary != hit.summary:
        snippet = summary
    instance_start = _view_instance_start(hit, applied)
    return replace(
        hit,
        summary=summary,
        snippet=snippet,
        instance_start=instance_start,
        extra=extra,
        overlay=applied.overlay,
        overlay_hidden=applied.overlay == "hide",
    )


def occurrence_to_add_hit(
    applied: OverlayOccurrenceOut,
    params: SearchQuery,
    *,
    source_type: str | None,
) -> SearchHit:
    kind = KIND_TASK if applied.component_type == "VTODO" else KIND_EVENT
    extra: dict[str, object] = {}
    if applied.status is not None:
        extra["status"] = applied.status
    if applied.priority is not None:
        extra["priority"] = int(applied.priority)
    if source_type is not None:
        extra["source_type"] = source_type
    resource_id = int(applied.resource_id) if applied.resource_id is not None else 0
    return SearchHit(
        kind=kind,
        resource_id=resource_id,
        collection_id=applied.collection_id,
        uid=applied.uid,
        summary=applied.summary,
        snippet=applied.summary,
        score=_add_score(kind, applied.instance_start, params.now),
        instance_start=applied.instance_start,
        extra=extra,
        overlay="add" if applied.overlay == "add" else applied.overlay,
        overlay_hidden=applied.overlay == "hide",
    )


def merge_search_hits_with_overlay(
    hits: list[SearchHit],
    applied_rows: list[OverlayOccurrenceOut],
    params: SearchQuery,
    *,
    overlay_collection_ids: set[int],
    source_types: dict[int, str],
) -> list[SearchHit]:
    """把 apply_occurrences 结果叠回命中，并追加 overlay-add。"""
    calendar_hits = [hit for hit in hits if hit.kind in _CALENDAR_KINDS]
    others = [hit for hit in hits if hit.kind not in _CALENDAR_KINDS]
    original_keys = {
        (hit.collection_id, uid)
        for hit in calendar_hits
        if (uid := hit.uid) is not None
        and not is_local_hit(hit)
        and hit.collection_id in overlay_collection_ids
    }
    applied_for_original: dict[tuple[int, str], OverlayOccurrenceOut] = {}
    adds: list[OverlayOccurrenceOut] = []
    for item in applied_rows:
        key = (item.collection_id, item.uid)
        if key in original_keys and item.overlay != "add":
            applied_for_original[key] = item
            continue
        is_hidden_add = (
            item.overlay == "hide" and item.resource_id is None and key not in original_keys
        )
        if item.overlay == "add" or is_hidden_add:
            adds.append(item)

    merged: list[SearchHit] = []
    for hit in calendar_hits:
        hit_key = (hit.collection_id, hit.uid) if hit.uid is not None else None
        applied = applied_for_original.get(hit_key) if hit_key is not None else None
        if applied is None:
            bound = hit
            if (
                not is_local_hit(hit)
                and hit.collection_id in overlay_collection_ids
                and hit.overlay == "none"
            ):
                bound = replace(hit, overlay="none", overlay_hidden=False)
            if _keep_index_hit(bound, applied=None, params=params):
                merged.append(bound)
            continue
        bound = bind_overlay_to_hit(hit, applied)
        if _keep_index_hit(bound, applied=applied, params=params):
            merged.append(bound)

    for item in adds:
        add_hit = occurrence_to_add_hit(
            item, params, source_type=source_types.get(item.collection_id)
        )
        if add_hit.kind not in params.kinds:
            continue
        if not _keep_add_hit(add_hit, item, params):
            continue
        merged.append(add_hit)

    merged.extend(others)
    merged.sort(key=lambda hit: (hit.score, hit.resource_id, hit.kind, hit.uid or ""), reverse=True)
    if params.cursor_score is not None and params.cursor_id is not None:
        merged = [hit for hit in merged if _after_cursor(hit, params)]
    return merged


async def apply_overlay_to_search_hits(
    session: AsyncSession,
    params: SearchQuery,
    hits: list[SearchHit],
) -> list[SearchHit]:
    """查询 sidecar 并对 event/task 命中叠覆盖层。local 集合原样返回。"""
    if not params.apply_overlay:
        return hits
    if not (params.kinds & _CALENDAR_KINDS):
        return hits
    if params.source == SourceType.LOCAL:
        return hits
    collection_ids, source_types = await _overlay_calendar_scope(session, params)
    overlay_ids = set(collection_ids)
    inputs: list[OverlayOccurrenceIn] = []
    for hit in hits:
        if hit.kind not in _CALENDAR_KINDS or is_local_hit(hit):
            continue
        if overlay_ids and hit.collection_id not in overlay_ids:
            continue
        occurrence = search_hit_to_occurrence(hit)
        if occurrence is None:
            continue
        inputs.append(occurrence)
    if not collection_ids and not inputs:
        return hits
    start, end = overlay_search_window(params)
    applied = await OverlayService().apply_occurrences(
        session,
        params.user_id,
        inputs,
        start=start,
        end=end,
        collection_ids=collection_ids or None,
    )
    return merge_search_hits_with_overlay(
        hits,
        applied,
        params,
        overlay_collection_ids=overlay_ids,
        source_types=source_types,
    )


def _view_instance_start(hit: SearchHit, applied: OverlayOccurrenceOut) -> datetime | None:
    patched_start = "dtstart" in applied.patch
    if hit.instance_start is None:
        if not patched_start:
            return None
        start = applied.instance_start
        return None if start == _SENTINEL_START else start
    start = applied.instance_start
    if start == _SENTINEL_START:
        return hit.instance_start
    return start


def _text_changed(applied: OverlayOccurrenceOut) -> bool:
    patch = applied.patch or {}
    return any(key in patch for key in ("summary", "description", "location"))


def _query_in_blob(query: str, *parts: str | None) -> bool:
    blob = " ".join(part for part in parts if part)
    if not blob:
        return False
    return query.casefold() in blob.casefold()


def _keep_index_hit(
    bound: SearchHit,
    *,
    applied: OverlayOccurrenceOut | None,
    params: SearchQuery,
) -> bool:
    if not _status_ok(bound, applied, params):
        return False
    if not _time_ok(bound, params):
        return False
    query = params.query
    if query is None:
        return True
    if applied is None or not _text_changed(applied):
        return True
    return _query_in_blob(query, applied.summary, applied.description, applied.location)


def _keep_add_hit(hit: SearchHit, applied: OverlayOccurrenceOut, params: SearchQuery) -> bool:
    if params.tags_any or params.tags_all:
        return False
    if not _status_ok(hit, applied, params):
        return False
    if not _time_ok(hit, params):
        return False
    if not _priority_ok(applied.priority, params):
        return False
    query = params.query
    if query is None:
        return True
    return _query_in_blob(query, applied.summary, applied.description, applied.location)


def _status_ok(hit: SearchHit, applied: OverlayOccurrenceOut | None, params: SearchQuery) -> bool:
    statuses = params.statuses or (() if params.status is None else (params.status,))
    if not statuses:
        return True
    status = applied.status if applied is not None else hit.extra.get("status")
    current = status if isinstance(status, str) else ""
    return any(current.casefold() == value.casefold() for value in statuses)


def _time_ok(hit: SearchHit, params: SearchQuery) -> bool:
    if not params.has_time_range or hit.instance_start is None:
        return True
    if params.start is not None and hit.instance_start < params.start:
        return False
    return params.end is None or hit.instance_start < params.end


def _priority_ok(priority: int | None, params: SearchQuery) -> bool:
    if params.priority is not None and priority != params.priority:
        return False
    if params.priority_bands:
        band_match = any(
            (band == "high" and priority is not None and 1 <= priority <= 4)
            or (band == "medium" and priority == 5)
            or (band == "low" and priority is not None and 6 <= priority <= 9)
            or (band == "none" and (priority is None or priority == 0))
            for band in params.priority_bands
        )
        if not band_match:
            return False
    lo, hi = params.priority_min, params.priority_max
    if lo is None and hi is None:
        return True
    if lo is not None and hi is not None and lo > hi:
        return False
    if lo == 0 and hi == 0:
        return priority is None or priority == 0
    if priority is None:
        return (lo is None or lo <= 0) and (hi is None or hi >= 0)
    if lo is not None and priority < lo:
        return False
    return hi is None or priority <= hi


def _after_cursor(hit: SearchHit, params: SearchQuery) -> bool:
    if params.cursor_score is None or params.cursor_id is None:
        return True
    if hit.score < params.cursor_score:
        return True
    if hit.score > params.cursor_score:
        return False
    if hit.resource_id < params.cursor_id:
        return True
    if hit.resource_id > params.cursor_id:
        return False
    if params.cursor_kind is None:
        return False
    return hit.kind < params.cursor_kind


def _add_score(kind: str, instance_start: datetime, now: datetime) -> float:
    days = abs((instance_start - now).total_seconds()) / 86400.0
    recency = math.exp(-days / RECENCY_HALFLIFE_DAYS)
    return W_RECENCY * recency + W_TYPE * TYPE_WEIGHT[kind]


async def _overlay_calendar_scope(
    session: AsyncSession, params: SearchQuery
) -> tuple[list[int], dict[int, str]]:
    stmt = select(DavCollection.id, DavCollection.source_type).where(
        DavCollection.user_id == params.user_id,
        DavCollection.deleted_at.is_(None),
        DavCollection.type == CollectionType.CALENDAR,
        DavCollection.source_type != SourceType.LOCAL,
    )
    if params.calendars is not None:
        if not params.calendars:
            return [], {}
        stmt = stmt.where(DavCollection.id.in_(params.calendars))
    if params.source is not None:
        stmt = stmt.where(DavCollection.source_type == params.source)
    rows = (await session.execute(stmt)).all()
    ids = [int(row.id) for row in rows]
    sources = {int(row.id): str(row.source_type) for row in rows}
    return ids, sources
