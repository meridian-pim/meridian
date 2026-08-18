"""跨类型搜索 REST。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.search.schemas import SearchHit
from meridian.domain.search.service import SearchService

router = APIRouter(tags=["search"])


class SearchHitOut(BaseModel):
    kind: str
    id: int
    collection_id: int
    uid: str | None
    summary: str | None
    snippet: str | None
    score: float
    instance_start: str | None
    extra: dict[str, Any] = Field(default_factory=dict)


class SearchOut(BaseModel):
    events: list[SearchHitOut]
    tasks: list[SearchHitOut]
    contacts: list[SearchHitOut]
    items: list[SearchHitOut]
    next_cursor: str | None = None


def _hit_out(hit: SearchHit) -> SearchHitOut:
    instance = hit.instance_start
    return SearchHitOut(
        kind=hit.kind,
        id=hit.resource_id,
        collection_id=hit.collection_id,
        uid=hit.uid,
        summary=hit.summary,
        snippet=hit.snippet,
        score=hit.score,
        instance_start=None if instance is None else instance.isoformat(),
        extra=dict(hit.extra),
    )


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
    priority: int | None = Query(default=None),
    source: str | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> SearchOut:
    runtime: RuntimeSettings = request.state.runtime
    result = await SearchService(runtime).search(
        session,
        user.id,
        query=q,
        kinds=set(kinds) if kinds else None,
        start=start,
        end=end,
        calendars=calendars or None,
        addressbooks=addressbooks or None,
        tags_any=tags_any or None,
        tags_all=tags_all or None,
        tags_not=tags_not or None,
        status=status,
        priority=priority,
        source=source,
        limit=clamp_limit(limit),
        cursor=decode_cursor(cursor),
    )
    next_cursor = None if result.next_cursor is None else encode_cursor(result.next_cursor)
    return SearchOut(
        events=[_hit_out(hit) for hit in result.events],
        tasks=[_hit_out(hit) for hit in result.tasks],
        contacts=[_hit_out(hit) for hit in result.contacts],
        items=[_hit_out(hit) for hit in result.items],
        next_cursor=next_cursor,
    )
