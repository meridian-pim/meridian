"""业务搜索、回收站和标签。所有新投影都有独立权限。"""

from __future__ import annotations

from datetime import datetime
from math import isfinite
from typing import Any, Literal

from mcp.server import MCPServer

from meridian.api.pagination import decode_cursor, encode_cursor, time_id_cursor
from meridian.core.clock import FrozenClock, get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.domain.search.schemas import parse_search_cursor, search_hit_public_id
from meridian.domain.search.service import SearchService
from meridian.domain.tags.service import TagService, tag_operation_status
from meridian.domain.trash.service import TrashService, title_from_raw
from meridian.mcp.context import (
    apply_overlay_view,
    current_principal,
    current_runtime,
    mcp_write_meta,
)
from meridian.mcp.limits import clamp_limit
from meridian.mcp.tools._business import bounds, number, snapshot, transaction, window


async def _tags(session: Any, uid: int) -> dict[str, Any]:
    revision, rows = await TagService().catalog(session, uid)
    return {
        **snapshot(),
        "revision": revision,
        "items": [
            {"id": str(r.id), "name": r.name, "display_name": r.display_name, "color": r.color}
            for r in rows
        ],
    }


def _search_clock(cursor: dict[str, Any] | None) -> FrozenClock:
    # 时间衰减参与排序，翻页必须沿用首页评分时间和相对日期基准。
    if cursor is None:
        return FrozenClock(get_clock().now())
    try:
        instant = datetime.fromisoformat(cursor["as_of"])
        if instant.tzinfo is None or not 1 < instant.year < 9999:
            raise ValueError
        return FrozenClock(instant)
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc


def register(server: MCPServer[Any]) -> None:
    """注册跨业务的受限列表和修改。"""

    @server.tool(
        name="search_extended",
        description="在已授权类型内统一搜索。工时只匹配描述，插件命中只随首页返回；日期按本人时区，end 不含。",
    )
    async def search_extended(
        query: str,
        kinds: list[str] | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            p = current_principal()
            supported = {"event", "task", "contact", *p.search_kinds}
            if "time.read" in p.scopes:
                supported.add("time_record")
            requested = set(kinds) if kinds is not None else supported
            if (
                not query.strip()
                or not requested
                or not requested <= supported
                or (end and not start)
            ):
                raise InvalidPayloadError("搜索条件无效")
            raw = decode_cursor(cursor)
            mark = parse_search_cursor(raw)
            if mark and (
                mark[2] not in requested or not isfinite(mark[0]) or not -(2**63) <= mark[1] < 2**63
            ):
                raise InvalidPayloadError("非法 cursor")
            clock = _search_clock(raw)
            as_of = clock.now().isoformat()
            left, right = (
                window(start, end, reference_day=clock.today_in(p.tzid))
                if start is not None
                else (None, None)
            )
            cap = clamp_limit(limit, current_runtime())
            result = await SearchService(current_runtime(), clock).search(
                session,
                uid,
                query=query,
                kinds=requested,
                start=left,
                end=right,
                calendars=None,
                addressbooks=None,
                tags_any=None,
                tags_all=None,
                tags_not=None,
                status=None,
                priority=None,
                source=None,
                limit=cap,
                cursor=raw,
                apply_overlay=apply_overlay_view(),
                include_time_snapshots=False,
            )
            body = bounds(left, right) if left and right else snapshot()
            body.update(
                as_of=as_of,
                kinds=sorted(requested),
                items=[
                    {
                        "kind": h.kind,
                        "id": str(search_hit_public_id(h)),
                        "summary": h.summary,
                        "instance_start": h.instance_start.isoformat()
                        if h.instance_start
                        else None,
                    }
                    for h in result.items
                ],
                next_cursor=encode_cursor({**result.next_cursor, "as_of": as_of})
                if result.next_cursor
                else None,
            )
            if requested & p.search_kinds:
                body["plugin_hits"] = [
                    {"kind": h.kind, "id": h.id, "title": h.title}
                    for h in result.plugin_hits
                    if h.kind in requested & p.search_kinds
                ][:cap]
            return body

    @server.tool(
        name="trash_list",
        description="按删除日期查本地可恢复日程、待办和联系人。end 不含；仅列出当前可用的单项恢复工具。",
    )
    async def trash_list(
        start: str,
        end: str | None = None,
        kind: Literal["event", "task", "contact"] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            left, right = window(start, end)
            before = time_id_cursor(cursor, time_key="deleted_at")
            if before and (before[0].tzinfo is None or not 0 < before[1] < 2**63):
                raise InvalidPayloadError("非法 cursor")
            kinds = {
                "VEVENT": ("event", "events.write", "event_restore"),
                "VTODO": ("task", "tasks.write", "todo_restore"),
                "VCARD": ("contact", "contacts.write", "contact_restore"),
            }
            included: list[str] = [kind] if kind else [v[0] for v in kinds.values()]
            page = await TrashService(current_runtime()).list(
                session,
                uid,
                types=included,
                deleted_after=left,
                deleted_before=right,
                limit=clamp_limit(limit, current_runtime()),
                cursor=cursor,
                restorable_only=True,
            )
            items = []
            p = current_principal()
            for row in page.items:
                label, scope, tool = kinds[row.component_type]
                items.append(
                    {
                        "id": str(row.id),
                        "kind": label,
                        "collection_id": str(row.collection_id),
                        "title": title_from_raw(row.component_type, row.raw_data),
                        "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None,
                        "revision": f"{row.generation}:{row.etag}",
                        "restore_tool": tool if p.writes and scope in p.scopes else None,
                    }
                )
            return {
                **bounds(left, right),
                "kinds": included,
                "items": items,
                "next_cursor": page.next_cursor,
            }

    @server.tool(
        name="tag_catalog",
        description="按显示顺序读取标签目录与修改所需版本。合并和删除仅在网页本人确认。",
    )
    async def tag_catalog() -> dict[str, Any]:
        async with transaction() as (session, uid):
            return await _tags(session, uid)

    @server.tool(name="tag_operation", description="用网页返回的操作编号查看本人的标签改写进度。")
    async def tag_operation(operation_id: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            status = await tag_operation_status(session, uid, number(operation_id))
            return {
                **snapshot(),
                "id": str(status.id),
                "state": status.state,
                "processed": status.processed,
                "total": status.total,
            }

    @server.tool(
        name="tag_color", description="用 tag_catalog 的 revision 改色，#RRGGBB 或 null 清除。"
    )
    async def tag_color(name: str, color: str | None, revision: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            service = TagService()
            await service.catalog(session, uid, expected=revision)
            await service.update(session, uid, name, color=color)
            return await _tags(session, uid)

    @server.tool(name="tag_order", description="按名称排序，未列出的标签保持相对顺序排在后面。")
    async def tag_order(names: list[str], revision: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            if not 1 <= len(names) <= 10000:
                raise InvalidPayloadError("请核对标签数量")
            service = TagService()
            await service.catalog(session, uid, expected=revision)
            await service.reorder(session, uid, names)
            return await _tags(session, uid)

    @server.tool(
        name="tag_rename",
        description="非合并改名，同步更新至多 50 条本地资源的标签。复杂或批量操作请在网页确认。",
    )
    async def tag_rename(name: str, new_name: str, revision: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            service = TagService()
            await service.catalog(session, uid, expected=revision)
            count = await service.rename_local(
                session, uid, name, new_name, runtime=current_runtime(), meta=mcp_write_meta()
            )
            return {**await _tags(session, uid), "processed": count, "total": count}
