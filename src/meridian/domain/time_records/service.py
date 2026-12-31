"""工时记录。独立表，不走 ResourceService.put。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：只改 ``time_records``。不写 ``resource_versions``，不推 ``sync_seq``。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord, TimerOperation
from meridian.db.models.user import User
from meridian.domain.time_records.repository import TimeRecordRepository

# ponytail: #tag 写在 description 里，几千条前 Python 侧聚合够用。共享标签词汇再升用户级表。
_TAG_RE = re.compile(r"(?<!\S)#([^\s#]+)")
_DESCRIPTION_MAX = 4096

_LINKABLE = frozenset({"VEVENT", "VTODO"})


class _Unset:
    __slots__ = ()


UNSET = _Unset()


def tags_from_description(description: str) -> list[str]:
    """从描述里抽出 TimeTagger 式 ``#tag``，保持出现顺序、去重。"""
    seen: set[str] = set()
    tags: list[str] = []
    for match in _TAG_RE.finditer(description):
        name = match.group(1)
        if name in seen:
            continue
        seen.add(name)
        tags.append(name)
    return tags


def _notify_live(session: AsyncSession, user_id: int) -> None:
    from meridian.domain.resources.service import queue_live_notify

    queue_live_notify(session, user_id, "time")


class TimeRecordService:
    def __init__(self) -> None:
        self._repo = TimeRecordRepository()

    async def get(self, session: AsyncSession, user_id: int, record_id: int) -> TimeRecord:
        """按 id 读取当前用户的记录。跨用户当不存在。只查询。"""
        row = await self._repo.get(session, record_id)
        if row is None or row.user_id != user_id:
            raise NotFoundError("工时记录不存在", record_id=record_id)
        return row

    async def active_segments(self, session: AsyncSession, user_id: int) -> list[TimeRecord]:
        """同一快照读取正在计时和已暂停的段。"""
        query = (
            select(TimeRecord)
            .where(TimeRecord.user_id == user_id, TimeRecord.ended_at.is_(None) | TimeRecord.paused)
            .order_by(TimeRecord.id)
        )
        return list(await session.scalars(query))

    async def guard_timer_write(
        self, session: AsyncSession, user_id: int, record_id: int | None = None
    ) -> None:
        """串行化同账号的助手计时请求。涉及设备操作链的变更须回到网页确认。"""
        await session.execute(
            select(User.id).where(User.id == user_id).with_for_update(key_share=True)
        )
        if record_id is not None and await session.scalar(
            select(TimerOperation.id)
            .where(TimerOperation.user_id == user_id, TimerOperation.record_id == record_id)
            .limit(1)
        ):
            raise ConflictError("请在网页核对计时状态")

    async def list_running(self, session: AsyncSession, user_id: int) -> list[TimeRecord]:
        """当前用户全部 running（``ended_at IS NULL``）。只查询。"""
        return await self._repo.list_running(session, user_id)

    async def list_page(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        linked_resource_id: int | None,
        before_started_at: datetime | None,
        before_id: int | None,
        limit: int,
        running_until: datetime | None = None,
        project_id: int | None = None,
    ) -> list[TimeRecord]:
        """窗口重叠或按关联资源列出。多取 1 条供游标。只查询。"""
        _require_list_window(start, end, linked_resource_id)
        if start is not None:
            start = _require_aware("start", start)
        if end is not None:
            end = _require_aware("end", end)
        return await self._repo.list_window(
            session,
            user_id,
            start=start,
            end=end,
            linked_resource_id=linked_resource_id,
            before_started_at=before_started_at,
            before_id=before_id,
            limit=limit,
            running_until=running_until,
            project_id=project_id,
        )

    async def summarize(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        start: datetime,
        end: datetime,
        project_id: int | None = None,
    ) -> dict[str, object]:
        """窗口内按 tag / 关联资源聚合秒数。running 按当前时刻截到窗口末。只查询。"""
        start = _require_aware("start", start)
        end = _require_aware("end", end)
        if end <= start:
            raise InvalidPayloadError("end 必须晚于 start")
        rows = await self._repo.list_for_summary(
            session, user_id, start=start, end=end, project_id=project_id
        )
        now = get_clock().now()
        by_tag: dict[str, int] = {}
        by_link: dict[tuple[int | None, str | None, str | None], int] = {}
        total = 0
        running = 0
        for row in rows:
            seconds = _overlap_seconds(row, start, end, now)
            if seconds <= 0:
                continue
            total += seconds
            if row.ended_at is None:
                running += 1
            key = (row.linked_resource_id, row.linked_summary, row.linked_component_type)
            by_link[key] = by_link.get(key, 0) + seconds
            tags = tags_from_description(row.description)
            if not tags:
                by_tag[""] = by_tag.get("", 0) + seconds
            for tag in tags:
                by_tag[tag] = by_tag.get(tag, 0) + seconds
        return {
            "start": start,
            "end": end,
            "total_seconds": total,
            "running_count": running,
            "by_tag": [
                {"name": name or None, "seconds": seconds}
                for name, seconds in sorted(by_tag.items(), key=lambda item: (-item[1], item[0]))
            ],
            "by_link": [
                {
                    "resource_id": resource_id,
                    "summary": summary,
                    "component_type": component_type,
                    "seconds": seconds,
                }
                for (resource_id, summary, component_type), seconds in sorted(
                    by_link.items(), key=lambda item: (-item[1], item[0][0] or 0)
                )
            ],
        }

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        description: str = "",
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        linked_resource_id: int | None = None,
        goal_polarity: str | None = None,
        target_ended_at: datetime | None = None,
        target_duration_ms: int | None = None,
    ) -> TimeRecord:
        """新建记录。省略 ``ended_at`` 即开始计时。只 flush，不 commit。"""
        text = _normalize_description(description)
        start = (
            _require_aware("started_at", started_at)
            if started_at is not None
            else get_clock().now()
        )
        end = _require_aware("ended_at", ended_at) if ended_at is not None else None
        _require_range(start, end)
        polarity = _normalize_polarity(goal_polarity)
        target_end = _resolve_target_end(
            started_at=start,
            target_ended_at=target_ended_at,
            target_duration_ms=target_duration_ms,
        )
        snapshot = await self._snapshot_link(session, user_id, linked_resource_id)
        row = TimeRecord(
            user_id=user_id,
            description=text,
            started_at=start,
            ended_at=end,
            linked_resource_id=snapshot[0],
            linked_component_type=snapshot[1],
            linked_summary=snapshot[2],
            planned_end_at=snapshot[3],
            goal_polarity=polarity,
            target_ended_at=target_end,
        )
        row = await self._repo.add(session, row)
        _notify_live(session, user_id)
        return row

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        record_id: int,
        *,
        timer_version: int | None = None,
        description: str | _Unset = UNSET,
        started_at: datetime | _Unset | None = UNSET,
        ended_at: datetime | _Unset | None = UNSET,
        linked_resource_id: int | _Unset | None = UNSET,
        goal_polarity: str | _Unset | None = UNSET,
        target_ended_at: datetime | _Unset | None = UNSET,
        target_duration_ms: int | _Unset | None = UNSET,
        reminded_at: datetime | _Unset | None = UNSET,
        overrun_reminded_at: datetime | _Unset | None = UNSET,
    ) -> TimeRecord:
        """部分更新。``ended_at=None`` 恢复为 running。只 flush，不 commit。"""
        row = (await self.lock_records(session, user_id, [record_id]))[record_id]
        if timer_version is not None and row.timer_version != timer_version:
            raise ConflictError("工时已变化，请刷新后重试")
        changed = False
        if not isinstance(description, _Unset):
            row.description = _normalize_description(description)
            changed = True
        if not isinstance(started_at, _Unset):
            if started_at is None:
                raise InvalidPayloadError("started_at 不能为空")
            row.started_at = _require_aware("started_at", started_at)
            changed = True
        if not isinstance(ended_at, _Unset):
            if ended_at is None and row.paused:
                raise ConflictError("请通过续计操作创建新段")
            row.ended_at = _require_aware("ended_at", ended_at) if ended_at is not None else None
            changed = True
        if not isinstance(linked_resource_id, _Unset):
            snapshot = await self._snapshot_link(session, user_id, linked_resource_id)
            row.linked_resource_id = snapshot[0]
            row.linked_component_type = snapshot[1]
            row.linked_summary = snapshot[2]
            row.planned_end_at = snapshot[3]
            row.reminded_at = None
            row.overrun_reminded_at = None
            changed = True
        if not isinstance(goal_polarity, _Unset):
            row.goal_polarity = _normalize_polarity(goal_polarity)
            changed = True
        if not isinstance(target_duration_ms, _Unset):
            if target_duration_ms is None:
                row.target_ended_at = None
            else:
                row.target_ended_at = _resolve_target_end(
                    started_at=row.started_at,
                    target_ended_at=None,
                    target_duration_ms=target_duration_ms,
                )
            row.reminded_at = None
            row.overrun_reminded_at = None
            changed = True
        elif not isinstance(target_ended_at, _Unset):
            row.target_ended_at = (
                _require_aware("target_ended_at", target_ended_at)
                if target_ended_at is not None
                else None
            )
            row.reminded_at = None
            row.overrun_reminded_at = None
            changed = True
        if not isinstance(reminded_at, _Unset):
            row.reminded_at = (
                _require_aware("reminded_at", reminded_at) if reminded_at is not None else None
            )
            changed = True
        if not isinstance(overrun_reminded_at, _Unset):
            row.overrun_reminded_at = (
                _require_aware("overrun_reminded_at", overrun_reminded_at)
                if overrun_reminded_at is not None
                else None
            )
            changed = True
        if not changed:
            raise InvalidPayloadError("没有可更新的字段")
        _require_range(row.started_at, row.ended_at)
        row.timer_version += 1
        row.updated_at = get_clock().now()
        flag_modified(row, "updated_at")
        await session.flush()
        _notify_live(session, user_id)
        return row

    async def lock_records(
        self, session: AsyncSession, user_id: int, ids: list[int]
    ) -> dict[int, TimeRecord]:
        """在同一个事务内按编号锁定，拒绝跨账号和缺失的操作对象。"""
        rows = await self._repo.lock(session, user_id, ids)
        if len(rows) != len(ids):
            raise NotFoundError("工时记录不存在")
        return {r.id: r for r in rows}

    async def paused(self, session: AsyncSession, user_id: int) -> list[TimeRecord]:
        """读取暂停段，不改变旧 running 接口语义。"""
        return await self._repo.list_paused(session, user_id)

    async def transition(
        self,
        session: AsyncSession,
        row: TimeRecord,
        action: str,
        version: int,
        *,
        at: datetime | None,
        goal_polarity: str | None,
        target_duration_ms: int | None,
        target: TimeRecord | None,
        target_version: int | None,
        description: str | None,
        linked_resource_id: int | None,
        replay_at: datetime | None = None,
    ) -> TimeRecord:
        """调用方已锁定、授权。只有宿主设备补传入口传入历史操作时间。"""
        now = get_clock().now()
        if replay_at is not None:
            point_in_time = _require_aware("replay_at", replay_at)
            if at is not None or action not in {"pause", "resume", "finish"} or point_in_time > now:
                raise InvalidPayloadError("补传动作或时间无效")
        if (target is None) != (target_version is None):
            raise InvalidPayloadError("切换目标版本不完整")
        if row.timer_version != version or (target and target.timer_version != target_version):
            raise ConflictError("计时状态已变化，请刷新后重试")
        if (target and action != "switch") or (
            (
                description is not None
                or linked_resource_id is not None
                or goal_polarity is not None
                or target_duration_ms is not None
            )
            and (action != "switch" or target)
        ):
            raise InvalidPayloadError("切换目标不明确")
        if at is not None and action not in ("correct", "split", "finish"):
            raise InvalidPayloadError("该操作使用当前时间")
        point = _require_aware("at", at) if at is not None else (replay_at or now)
        original_end = row.ended_at
        resume_from = (
            target.ended_at
            if target and target.paused
            else original_end
            if action == "resume"
            else None
        )
        if action == "split":
            if (
                row.paused
                or not original_end
                or not at
                or not row.started_at < point < original_end
                or original_end > now
            ):
                raise InvalidPayloadError("拆分点须在已完成工时内部")
            row.ended_at = point
        elif action in ("resume", "restart"):
            if not original_end or row.paused != (action == "resume") or original_end > point:
                raise ConflictError("只能续计已暂停的记录或重新开始历史记录")
            row.paused = False
        elif action == "finish" and row.paused:
            if at is not None:
                raise InvalidPayloadError("暂停段已截断")
            row.paused = False
        else:
            if original_end is not None:
                raise ConflictError("该记录已停止计时")
            if (action == "correct" and not at) or point > now:
                raise InvalidPayloadError("修正时间不能晚于当前时间")
            if action == "correct":
                row.started_at = point
            else:
                if point <= row.started_at:
                    raise InvalidPayloadError("停止时间须晚于开始时间")
                row.ended_at = point
                row.paused = action == "pause"

        # 重启只消费并发版本，原记录内容、时间及更新时间保持原样。
        row.timer_version += 1
        if action == "restart":
            flag_modified(row, "updated_at")
        else:
            row.updated_at = now
            flag_modified(row, "updated_at")
        result = row
        if action == "switch" and target:
            if target.ended_at is None or target.ended_at > now:
                raise ConflictError("切换目标必须是已停止的记录")
            target.timer_version += 1
            if target.paused:
                target.paused = False
                target.updated_at = now
                flag_modified(target, "updated_at")
            else:
                flag_modified(target, "updated_at")
            source = target
        else:
            source = row
        if action == "switch" and not target:
            if not linked_resource_id and not (description or "").strip():
                raise InvalidPayloadError("需要明确的切换目标")
            result = await self.create(
                session,
                row.user_id,
                description=description or "",
                started_at=now,
                goal_polarity=goal_polarity,
                target_duration_ms=target_duration_ms,
                linked_resource_id=linked_resource_id,
            )
        elif action in ("resume", "restart", "split", "switch"):
            goal = source.target_ended_at
            if goal and action != "split":
                remaining = goal - (resume_from or source.started_at)
                goal = now + remaining if remaining > timedelta(0) else None
            result = TimeRecord(
                user_id=row.user_id,
                description=source.description,
                project_id=source.project_id,
                started_at=point,
                ended_at=original_end if action == "split" else None,
                linked_resource_id=source.linked_resource_id,
                linked_component_type=source.linked_component_type,
                linked_summary=source.linked_summary,
                planned_end_at=source.planned_end_at,
                goal_polarity=source.goal_polarity,
                target_ended_at=goal,
            )
            session.add(result)
        await session.flush()
        _notify_live(session, row.user_id)
        return result

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        record_id: int,
        *,
        timer_version: int | None = None,
    ) -> None:
        """硬删一条记录。只 flush，不 commit。"""
        row = (await self.lock_records(session, user_id, [record_id]))[record_id]
        if timer_version is not None and row.timer_version != timer_version:
            raise ConflictError("工时已变化，请刷新后再确认删除")
        await self._repo.delete(session, row)
        _notify_live(session, user_id)

    async def _snapshot_link(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | None,
    ) -> tuple[int | None, str | None, str | None, datetime | None]:
        if resource_id is None:
            return None, None, None, None
        found = await self._repo.get_linkable(session, user_id, resource_id)
        if found is None:
            raise NotFoundError("关联的事件或待办不存在", resource_id=resource_id)
        resource, index = found
        if resource.component_type not in _LINKABLE:
            raise InvalidPayloadError(
                "只能关联事件或待办",
                resource_id=resource_id,
                component_type=resource.component_type,
            )
        return (
            resource.id,
            resource.component_type,
            _summary_of(resource, index),
            _planned_end_of(resource, index),
        )


_POLARITIES = frozenset({"longer", "shorter"})


def _normalize_description(value: str) -> str:
    text = value.strip()
    if len(text) > _DESCRIPTION_MAX:
        raise InvalidPayloadError(
            f"description 不能超过 {_DESCRIPTION_MAX} 字",
            length=len(text),
        )
    return text


def _normalize_polarity(value: str | None) -> str | None:
    if value is None:
        return None
    if value not in _POLARITIES:
        raise InvalidPayloadError("goal_polarity 必须是 longer 或 shorter", value=value)
    return value


def _resolve_target_end(
    *,
    started_at: datetime,
    target_ended_at: datetime | None,
    target_duration_ms: int | None,
) -> datetime | None:
    if target_ended_at is not None and target_duration_ms is not None:
        raise InvalidPayloadError("target_ended_at 与 target_duration_ms 只能二选一")
    if target_duration_ms is not None:
        if target_duration_ms < 1:
            raise InvalidPayloadError("target_duration_ms 必须为正整数")
        return started_at + timedelta(milliseconds=target_duration_ms)
    if target_ended_at is None:
        return None
    end = _require_aware("target_ended_at", target_ended_at)
    if end < started_at:
        raise InvalidPayloadError("target_ended_at 不能早于 started_at")
    return end


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None:
        raise InvalidPayloadError(f"{name} 必须带时区", field=name)
    return value


def _require_range(started_at: datetime, ended_at: datetime | None) -> None:
    if ended_at is not None and ended_at < started_at:
        raise InvalidPayloadError("ended_at 不能早于 started_at")


def _require_list_window(
    start: datetime | None,
    end: datetime | None,
    linked_resource_id: int | None,
) -> None:
    if start is None and end is None and linked_resource_id is None:
        raise InvalidPayloadError("需要 start/end 或 linked_resource_id")
    if (start is None) ^ (end is None):
        raise InvalidPayloadError("start 与 end 必须同时提供")
    if start is not None and end is not None and end <= start:
        raise InvalidPayloadError("end 必须晚于 start")


def _summary_of(resource: DavResource, index: CalendarIndex | None) -> str | None:
    if index is not None and index.summary:
        return index.summary
    return None


def _planned_end_of(resource: DavResource, index: CalendarIndex | None) -> datetime | None:
    if index is None:
        return None
    if resource.component_type == "VTODO":
        return index.due_utc or index.dtend_utc
    return index.dtend_utc


def _overlap_seconds(
    row: TimeRecord,
    start: datetime,
    end: datetime,
    now: datetime,
) -> int:
    finish = row.ended_at if row.ended_at is not None else now
    overlap_start = max(row.started_at, start)
    overlap_end = min(finish, end)
    if overlap_end <= overlap_start:
        return 0
    return int((overlap_end - overlap_start) / timedelta(seconds=1))
