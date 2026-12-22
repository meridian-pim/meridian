"""跨类型搜索 REST。"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.misc import PluginSearchHitOut, SearchHitOut, SearchKindsOut, SearchOut
from meridian.api.schemas.tasks import PriorityBandIn
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.search.schemas import (
    SEARCH_KIND_ORDER,
    PluginSearchHit,
    SearchHit,
    search_hit_public_id,
)
from meridian.domain.search.service import SearchService
from meridian.domain.search.syntax import parse_search_syntax
from meridian.plugins.search import enabled_search_kinds_for_user

router = APIRouter(tags=["search"])


def _hit_out(hit: SearchHit) -> SearchHitOut:
    instance = hit.instance_start
    return SearchHitOut.model_validate(
        {
            "kind": hit.kind,
            "id": search_hit_public_id(hit),
            "collection_id": hit.collection_id,
            "uid": hit.uid,
            "summary": hit.summary,
            "snippet": hit.snippet,
            "score": hit.score,
            "instance_start": None if instance is None else instance.isoformat(),
            "extra": dict(hit.extra),
            "overlay": hit.overlay,
            "overlay_hidden": hit.overlay_hidden,
        }
    )


def _plugin_hit_out(hit: PluginSearchHit) -> PluginSearchHitOut:
    return PluginSearchHitOut(
        plugin_id=hit.plugin_id,
        kind=hit.kind,
        id=hit.id,
        title=hit.title,
        href=hit.href,
        snippet=hit.snippet,
        score=hit.score,
    )


def _date_bound(value: date | None, tzid: str) -> datetime | None:
    if value is None:
        return None
    return datetime.combine(value, time.min, tzinfo=ZoneInfo(tzid))


@router.get("/search/kinds", summary="可搜 kinds", response_model=SearchKindsOut)
async def search_kinds(session: ApiSession, user: ApiUser) -> SearchKindsOut:
    plugin = sorted(await enabled_search_kinds_for_user(session, user.id))
    return SearchKindsOut(kinds=[*SEARCH_KIND_ORDER, *plugin], plugin_kinds=plugin)


@router.get("/search", summary="跨类型搜索", response_model=SearchOut)
async def search(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    q: str | None = Query(default=None),
    kinds: list[str] | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    calendars: list[int] | None = Query(default=None),
    addressbooks: list[int] | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    tags_all: list[str] | None = Query(default=None),
    tags_not: list[str] | None = Query(default=None),
    status: str | None = Query(default=None),
    statuses: list[str] | None = Query(default=None),
    priority: int | None = Query(default=None),
    priority_min: int | None = Query(default=None),
    priority_max: int | None = Query(default=None),
    priority_bands: list[PriorityBandIn] | None = Query(default=None),
    source: str | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> SearchOut:
    runtime: RuntimeSettings = request.state.runtime
    syntax = parse_search_syntax(q)
    query_text = syntax.query
    merged_tags = list(syntax.tags_any)
    if tags_any:
        merged_tags.extend(tags_any)
    start_at = start if start is not None else _date_bound(syntax.after, user.default_tzid)
    end_at = end if end is not None else _date_bound(syntax.before, user.default_tzid)
    status_value = status if status is not None else syntax.status
    result = await SearchService(runtime).search(
        session,
        user.id,
        query=query_text,
        kinds=set(kinds) if kinds else None,
        start=start_at,
        end=end_at,
        calendars=calendars or None,
        addressbooks=addressbooks or None,
        tags_any=merged_tags or None,
        tags_all=tags_all or None,
        tags_not=tags_not or None,
        status=status_value,
        priority=priority,
        priority_min=priority_min,
        priority_max=priority_max,
        statuses=statuses,
        priority_bands=None if priority_bands is None else [str(band) for band in priority_bands],
        source=source,
        limit=clamp_limit(limit),
        cursor=decode_cursor(cursor),
    )
    next_cursor = None if result.next_cursor is None else encode_cursor(result.next_cursor)
    return SearchOut(
        events=[_hit_out(hit) for hit in result.events],
        tasks=[_hit_out(hit) for hit in result.tasks],
        contacts=[_hit_out(hit) for hit in result.contacts],
        time_records=[_hit_out(hit) for hit in result.time_records],
        items=[_hit_out(hit) for hit in result.items],
        plugin_hits=[_plugin_hit_out(hit) for hit in result.plugin_hits],
        next_cursor=next_cursor,
    )
