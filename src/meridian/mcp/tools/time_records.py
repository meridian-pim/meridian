"""工时与计时。仅投影工时字段，不转发关联对象、设备操作或历史快照。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from mcp.server import MCPServer

from meridian.api.pagination import encode_cursor, time_id_cursor
from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError
from meridian.domain.idempotency.service import IdempotencyService
from meridian.domain.time_records.service import TimeRecordService
from meridian.mcp.context import current_principal, current_runtime
from meridian.mcp.limits import clamp_limit
from meridian.mcp.tools._business import bounds, number, optional_id, snapshot, transaction, window


def _record(row: Any) -> dict[str, Any]:
    item = {
        "id": str(row.id),
        "description": row.description,
        "started_at": row.started_at.isoformat(),
        "ended_at": row.ended_at.isoformat() if row.ended_at else None,
        "state": "paused" if row.paused else "running" if row.ended_at is None else "finished",
        "timer_version": str(row.timer_version),
    }
    if "projects.read" in current_principal().scopes:
        item["project_id"] = str(row.project_id) if row.project_id else None
        item["project_version"] = str(row.project_version)
    return item


def _project(project_id: str | None) -> int | None:
    if project_id is not None and "projects.read" not in current_principal().scopes:
        raise InvalidPayloadError("项目筛选不可用")
    return optional_id(project_id)


def _instant(raw: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise InvalidPayloadError("请提供 ISO 时间") from exc
    if value.tzinfo is None:
        zone = ZoneInfo(current_principal().tzid)
        value = value.replace(tzinfo=zone)
        if value.utcoffset() != value.replace(fold=1).utcoffset():
            raise InvalidPayloadError("夏令时边界请明确提供 UTC 偏移量")
    return value.astimezone(UTC)


def _finished(start: str, end: str) -> tuple[datetime, datetime]:
    left, right = _instant(start), _instant(end)
    if left >= right or right > get_clock().now():
        raise InvalidPayloadError("请提供已完成的工时时段")
    return left, right


async def _check_start(
    service: TimeRecordService, session: Any, uid: int, description: str, exclude: int | None = None
) -> None:
    rows = await service.active_segments(session, uid)
    if not description.strip() or any(
        r.id != exclude and r.description == description.strip() for r in rows
    ):
        raise ConflictError("需要明确且不重复的计时描述，请核对 timer_status")


def register(server: MCPServer[Any]) -> None:
    """注册独立的工时和计时工具。"""

    @server.tool(
        name="time_list",
        description="按重叠区间列出工时，start 为本地日期或相对范围，end 不含。项目筛选需项目读取。",
    )
    async def time_list(
        start: str,
        end: str | None = None,
        project_id: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            left, right = window(start, end)
            cap = clamp_limit(limit, current_runtime())
            before = time_id_cursor(cursor, time_key="started_at")
            if before and (before[0].tzinfo is None or not 0 < before[1] < 2**63):
                raise InvalidPayloadError("非法 cursor")
            rows = await TimeRecordService().list_page(
                session,
                uid,
                start=left,
                end=right,
                linked_resource_id=None,
                before_started_at=before[0] if before else None,
                before_id=before[1] if before else None,
                limit=cap + 1,
                running_until=get_clock().now(),
                project_id=_project(project_id),
            )
            next_cursor = None
            if len(rows) > cap:
                last = rows[cap - 1]
                next_cursor = encode_cursor(
                    {"started_at": last.started_at.isoformat(), "id": last.id}
                )
            body = {
                **bounds(left, right),
                "items": [_record(r) for r in rows[:cap]],
                "next_cursor": next_cursor,
            }
            if project_id is not None:
                body["project_filter"] = project_id
            return body

    @server.tool(
        name="time_summary",
        description="按账号时区截取区间内秒数和描述中的 #标签。end 不含，计时中截到当前。",
    )
    async def time_summary(
        start: str, end: str | None = None, project_id: str | None = None
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            left, right = window(start, end)
            totals = await TimeRecordService().summarize(
                session, uid, start=left, end=right, project_id=_project(project_id)
            )
            body = {
                **bounds(left, right),
                **{key: totals[key] for key in ("total_seconds", "running_count", "by_tag")},
            }
            if project_id is not None:
                body["project_filter"] = project_id
            return body

    @server.tool(
        name="timer_status",
        description="列出所有运行中和暂停的计时段，操作前核对编号和 timer_version。",
    )
    async def timer_status() -> dict[str, Any]:
        async with transaction() as (session, uid):
            rows = await TimeRecordService().active_segments(session, uid)
            return {**snapshot(), "items": [_record(r) for r in rows]}

    @server.tool(
        name="time_add",
        description="补录已完成的工时。ISO 时间默认账号时区；client_token 为一次性请求号。",
    )
    async def time_add(
        description: str, started_at: str, ended_at: str, client_token: str
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            left, right = _finished(started_at, ended_at)
            await IdempotencyService().reserve_once(
                session, user_id=uid, scope="mcp_time_add", client_token=client_token
            )
            row = await TimeRecordService().create(
                session, uid, description=description, started_at=left, ended_at=right
            )
            return {**snapshot(), "record": _record(row)}

    @server.tool(
        name="time_edit",
        description="按 timer_version 编辑已完成工时的描述和起止时间，不能改计时状态。",
    )
    async def time_edit(
        record_id: str, timer_version: str, description: str, started_at: str, ended_at: str
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            rid = number(record_id)
            service = TimeRecordService()
            await service.guard_timer_write(session, uid, rid)
            original = (await service.lock_records(session, uid, [rid]))[rid]
            if original.paused or original.ended_at is None:
                raise ConflictError("请先结束计时")
            left, right = _finished(started_at, ended_at)
            row = await service.update(
                session,
                uid,
                rid,
                timer_version=number(timer_version),
                description=description,
                started_at=left,
                ended_at=right,
            )
            return {**snapshot(), "record": _record(row)}

    @server.tool(
        name="timer_start",
        description="明确描述后新开独立计时，不切换其他计时。每次提供一次性 client_token。",
    )
    async def timer_start(description: str, client_token: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            service = TimeRecordService()
            await service.guard_timer_write(session, uid)
            await IdempotencyService().reserve_once(
                session, user_id=uid, scope="mcp_timer", client_token=client_token
            )
            await _check_start(service, session, uid, description)
            row = await service.create(session, uid, description=description)
            return {**snapshot(), "record": _record(row)}

    @server.tool(
        name="timer_action",
        description="按明确编号和 timer_version 暂停、续计或结束。续计返回新段编号，交接请用网页。",
    )
    async def timer_action(
        record_id: str, timer_version: str, action: Literal["pause", "resume", "finish"]
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            rid = number(record_id)
            service = TimeRecordService()
            await service.guard_timer_write(session, uid, rid)
            row = (await service.lock_records(session, uid, [rid]))[rid]
            if action == "resume":
                await _check_start(service, session, uid, row.description, rid)
            result = await service.transition(
                session,
                row,
                action,
                number(timer_version),
                at=None,
                goal_polarity=None,
                target_duration_ms=None,
                target=None,
                target_version=None,
                description=None,
                linked_resource_id=None,
            )
            return {**snapshot(), "record": _record(result)}
