"""统一 Search Service：日历、待办、联系人。

Web UI 与 MCP 必须共用这一入口，不在 adapter 里各写一套查询。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import CompoundSelect, Select

from meridian.core.clock import Clock, get_clock
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.search.repository import SearchRepository
from meridian.domain.search.schemas import (
    KIND_CONTACT,
    KIND_EVENT,
    KIND_TASK,
    KIND_TIME_RECORD,
    SearchHit,
    SearchQuery,
    SearchResult,
    build_search_query,
    cursor_payload,
)


class SearchService:
    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()
        self._repo = SearchRepository()

    def prepare(
        self,
        user_id: int,
        *,
        query: str | None,
        kinds: set[str] | None,
        start: datetime | None,
        end: datetime | None,
        calendars: list[int] | None,
        addressbooks: list[int] | None,
        tags_any: list[str] | None,
        tags_all: list[str] | None,
        tags_not: list[str] | None,
        status: str | None,
        priority: int | None,
        priority_min: int | None = None,
        priority_max: int | None = None,
        source: str | None,
        limit: int,
        cursor: dict[str, object] | None,
    ) -> SearchQuery:
        """归一化搜索参数。无副作用。"""
        return build_search_query(
            user_id=user_id,
            query=query,
            kinds=kinds,
            start=start,
            end=end,
            calendars=calendars,
            addressbooks=addressbooks,
            tags_any=tags_any,
            tags_all=tags_all,
            tags_not=tags_not,
            status=status,
            priority=priority,
            priority_min=priority_min,
            priority_max=priority_max,
            source=source,
            limit=limit,
            cursor=cursor,
            now=self._clock.now(),
            phone_suffix_digits=self._runtime.contacts.phone_suffix_digits,
        )

    async def search(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        query: str | None,
        kinds: set[str] | None,
        start: datetime | None,
        end: datetime | None,
        calendars: list[int] | None,
        addressbooks: list[int] | None,
        tags_any: list[str] | None,
        tags_all: list[str] | None,
        tags_not: list[str] | None,
        status: str | None,
        priority: int | None,
        priority_min: int | None = None,
        priority_max: int | None = None,
        source: str | None,
        limit: int,
        cursor: dict[str, object] | None,
    ) -> SearchResult:
        """跨类型搜索并按 event/task/contact 分组。

        事务边界：调用方持有 session。本方法只查询，不 flush、不 commit。
        无额外副作用。
        """
        params = self.prepare(
            user_id,
            query=query,
            kinds=kinds,
            start=start,
            end=end,
            calendars=calendars,
            addressbooks=addressbooks,
            tags_any=tags_any,
            tags_all=tags_all,
            tags_not=tags_not,
            status=status,
            priority=priority,
            priority_min=priority_min,
            priority_max=priority_max,
            source=source,
            limit=limit,
            cursor=cursor,
        )
        hits = await self._repo.fetch(session, params)
        page = hits[: params.limit]
        next_cursor = None
        if len(hits) > params.limit and page:
            next_cursor = cursor_payload(page[-1])
        return _group_hits(page, next_cursor)

    async def explain(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        target: str,
        query: str | None,
        kinds: set[str] | None,
        start: datetime | None,
        end: datetime | None,
        calendars: list[int] | None,
        addressbooks: list[int] | None,
        tags_any: list[str] | None,
        tags_all: list[str] | None,
        tags_not: list[str] | None,
        status: str | None,
        priority: int | None,
        priority_min: int | None = None,
        priority_max: int | None = None,
        source: str | None,
        limit: int,
        cursor: dict[str, object] | None,
    ) -> str:
        """对主查询跑 EXPLAIN。只查询，不 flush、不 commit。"""
        params = self.prepare(
            user_id,
            query=query,
            kinds=kinds,
            start=start,
            end=end,
            calendars=calendars,
            addressbooks=addressbooks,
            tags_any=tags_any,
            tags_all=tags_all,
            tags_not=tags_not,
            status=status,
            priority=priority,
            priority_min=priority_min,
            priority_max=priority_max,
            source=source,
            limit=limit,
            cursor=cursor,
        )
        if target == KIND_CONTACT:
            stmt: Select[Any] | CompoundSelect[Any] = self._repo.contact_select(params)
        elif target in {KIND_EVENT, KIND_TASK}:
            stmt = self._repo.calendar_select(params, target)
        elif target == KIND_TIME_RECORD:
            stmt = self._repo.time_record_select(params)
        else:
            ranked = self._repo.ranked_select(params)
            if ranked is None:
                return ""
            stmt = ranked
        return await self._repo.explain(session, stmt)


def _group_hits(hits: list[SearchHit], next_cursor: dict[str, object] | None) -> SearchResult:
    events = [hit for hit in hits if hit.kind == KIND_EVENT]
    tasks = [hit for hit in hits if hit.kind == KIND_TASK]
    contacts = [hit for hit in hits if hit.kind == KIND_CONTACT]
    time_records = [hit for hit in hits if hit.kind == KIND_TIME_RECORD]
    return SearchResult(
        events=events,
        tasks=tasks,
        contacts=contacts,
        time_records=time_records,
        next_cursor=next_cursor,
        items=hits,
    )
