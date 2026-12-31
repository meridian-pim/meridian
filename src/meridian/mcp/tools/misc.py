"""其它工具：``highlights`` / ``search`` / ``tag_list``。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mcp.server import MCPServer

from meridian.core.errors import InvalidPayloadError
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.search.service import SearchService
from meridian.domain.tags.service import TagService
from meridian.mcp.context import apply_overlay_view, current_principal, current_runtime, mcp_session
from meridian.mcp.errors import wrap_domain
from meridian.mcp.limits import clamp_limit
from meridian.mcp.serialize import occurrence_summary, search_result_body, tag_count_summary
from meridian.mcp.timeparse import parse_optional_range, parse_time_range


def _highlights_window(
    start: str | None,
    end: str | None,
    days: int | None,
    tzid: str,
    week_start: int,
) -> tuple[datetime, datetime]:
    if start is not None or end is not None:
        window_start, window_end = parse_optional_range(start, end, tzid, week_start=week_start)
        if window_start is None or window_end is None:
            raise InvalidPayloadError("start 与 end 需成对给出，或改用相对短语 / days")
        if window_end <= window_start:
            raise InvalidPayloadError("end 必须晚于 start")
        return window_start, window_end
    if days is not None:
        if days < 1:
            raise InvalidPayloadError("days 必须为正整数", days=days)
        return parse_time_range(f"next {days} days", tzid, week_start=week_start)
    return parse_time_range("next 7 days", tzid, week_start=week_start)


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="highlights",
        description=(
            "生日、纪念日等派生事件，查「张三生日」也可先 search 联系人；"
            "本工具看未来窗口内的 generated 事件。"
            "start/end 用 ISO 8601 或 today / tomorrow / this week / next N days；"
            "只给 days 则从今天起 N 天；都省略则默认未来 7 天。limit 会被钳制。"
        ),
    )
    async def highlights(
        start: str | None = None,
        end: str | None = None,
        days: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            window_start, window_end = _highlights_window(
                start, end, days, principal.tzid, principal.week_start
            )
            cap = clamp_limit(limit, runtime)
            async with mcp_session() as session:
                collection = await CollectionService().get_by_slug(
                    session,
                    principal.user_id,
                    "calendar",
                    runtime.collections.default_highlights_slug,
                )
                overlay = apply_overlay_view()
                occurrences = await EventService(runtime).list_occurrence_views(
                    session,
                    principal.user_id,
                    [collection.id],
                    window_start,
                    window_end,
                    component_type="VEVENT",
                    default_tzid=principal.tzid,
                    apply_overlay=overlay,
                )
                sliced = occurrences[:cap]
                tag_ids = [int(row.resource_id) for row in sliced if row.resource_id is not None]
                tag_map = await TagService().list_for_resources(session, tag_ids, order_by="name")
                return {
                    "items": [
                        occurrence_summary(
                            row,
                            principal.tzid,
                            tags=_highlight_tags(row, tag_map),
                            include_overlay=overlay,
                        )
                        for row in sliced
                    ]
                }
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="search",
        description=(
            "跨 event / task / contact 统一搜索。"
            "时间窗口用 ISO 8601 或 today / tomorrow / this week / next N days。"
            '找 #AMC 待办：query 或 tags_any=["AMC"] 且 kinds=["task"]。'
            "还可筛 calendars、addressbooks、tags_all、tags_not、status、priority、source。"
        ),
    )
    async def search(
        query: str | None = None,
        kinds: list[str] | None = None,
        start: str | None = None,
        end: str | None = None,
        calendars: list[int] | None = None,
        addressbooks: list[int] | None = None,
        tags_any: list[str] | None = None,
        tags_all: list[str] | None = None,
        tags_not: list[str] | None = None,
        status: str | None = None,
        priority: int | None = None,
        source: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            supported = {"event", "task", "contact"}
            if kinds and not set(kinds) <= supported:
                raise InvalidPayloadError("不支持的搜索类型")
            range_start, range_end = parse_optional_range(
                start, end, principal.tzid, week_start=principal.week_start
            )
            async with mcp_session() as session:
                result = await SearchService(runtime).search(
                    session,
                    principal.user_id,
                    query=query,
                    kinds=set(kinds) if kinds else supported,
                    start=range_start,
                    end=range_end,
                    calendars=calendars or None,
                    addressbooks=addressbooks or None,
                    tags_any=tags_any or None,
                    tags_all=tags_all or None,
                    tags_not=tags_not or None,
                    status=status,
                    priority=priority,
                    source=source,
                    limit=clamp_limit(limit, runtime),
                    cursor=None,
                    apply_overlay=apply_overlay_view(),
                )
                return search_result_body(result, principal.tzid)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="tag_list",
        description=(
            "列出当前用户已有标签及 event/task/contact 计数，以免自造标签名。"
            "写事件或待办前先用本工具核对 name。"
        ),
    )
    async def tag_list() -> dict[str, Any]:
        principal = current_principal()
        try:
            async with mcp_session() as session:
                rows = await TagService().list_with_counts(
                    session, principal.user_id, order_by="name"
                )
                return {"tags": [tag_count_summary(row) for row in rows]}
        except Exception as exc:
            wrap_domain(exc)


def _highlight_tags(row: Any, tag_map: dict[int, Any]) -> list[str]:
    rid = getattr(row, "resource_id", None)
    if rid is None:
        return []
    return [tag.name for tag in tag_map.get(int(rid), [])]
