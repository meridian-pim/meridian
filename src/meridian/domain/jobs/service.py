"""任务队列：入队、领取、心跳、完成、失败、跳过忙碌、取消、僵尸回收。

事务边界：方法接收 session，只 flush，不 commit。``claim`` / ``complete`` /
``fail`` 预期在 ``session_scope``（会 commit）里调用。
副作用：改 ``job_queue`` / ``job_runs``；不写 collection_changes。时钟走 ``get_clock()``。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidJobError, JobConflictError, NotFoundError, UnknownJobError
from meridian.core.job_registry import JOBS, JobDescriptor
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.types import JobRunStatus, JobState, JobTrigger
from meridian.plugins.names import PLUGIN_JOB_PREFIX

_ACTIVE_STATES = (JobState.PENDING, JobState.WAITING, JobState.RUNNING)
_TERMINAL_STATES = (JobState.DONE, JobState.FAILED, JobState.CANCELLED)
_MAX_DURATION_MS = 2_147_483_647
_TRIGGER_KEY = "_trigger"
_ACTOR_KEY = "_actor_id"
_RESUME_KEY = "_resume"
_RESERVED_PAYLOAD_KEYS = frozenset({_TRIGGER_KEY, _ACTOR_KEY, _RESUME_KEY})


def _duration_ms(started: datetime, finished: datetime) -> int:
    elapsed = finished - started
    return max(0, min(int(elapsed.total_seconds() * 1000), _MAX_DURATION_MS))


def _backoff_seconds(descriptor: JobDescriptor, attempts: int) -> int:
    delays = descriptor.backoff_seconds
    if not delays:
        return 30
    return delays[min(max(attempts - 1, 0), len(delays) - 1)]


def _clear_lock(item: JobQueueItem) -> None:
    item.locked_by = None
    item.locked_at = None


def _as_trigger(raw: object) -> str:
    try:
        return JobTrigger(str(raw)).value
    except ValueError:
        return JobTrigger.MANUAL.value


def _as_actor_id(raw: object) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _descriptor_or_default(name: str, *, max_attempts: int) -> JobDescriptor:
    try:
        return JOBS.get(name)
    except UnknownJobError:
        return JobDescriptor(
            name=name,
            title=name,
            description="",
            max_attempts=max_attempts,
        )


def _runnable_in_recovery(name: InstrumentedAttribute[str]) -> ColumnElement[bool]:
    from meridian.plugins.loader import get_loaded_plugins

    if not get_loaded_plugins().recovering:
        return true()
    names = [job_name for job_name in JOBS.names() if job_name.startswith(PLUGIN_JOB_PREFIX)]
    return or_(~name.startswith(PLUGIN_JOB_PREFIX, autoescape=True), name.in_(names))


def _is_json_friendly(value: object) -> bool:
    if value is None or isinstance(value, (bool, str)):
        return True
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_is_json_friendly(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and _is_json_friendly(item) for key, item in value.items())
    return False


def _validate_enqueue_payload(name: str, payload: dict[str, object]) -> None:
    reserved = sorted(
        key for key in payload if isinstance(key, str) and key in _RESERVED_PAYLOAD_KEYS
    )
    if reserved:
        raise InvalidJobError(
            f"payload 不能包含保留键 {', '.join(reserved)}",
            job_name=name,
        )
    if not _is_json_friendly(payload):
        raise InvalidJobError(
            "payload 的键必须是字符串，值必须是 JSON 可序列化类型"
            "（None / bool / int / 有限 float / str / list / dict）",
            job_name=name,
        )


def _carry_resume(item: JobQueueItem, run: JobRun, descriptor: JobDescriptor) -> None:
    """可恢复任务把 checkpoint 写入 payload._resume；否则去掉残留键。"""
    if descriptor.resumable and run.checkpoint:
        item.payload = {**dict(item.payload), _RESUME_KEY: dict(run.checkpoint)}
        return
    if not descriptor.resumable and _RESUME_KEY in item.payload:
        payload = dict(item.payload)
        payload.pop(_RESUME_KEY, None)
        item.payload = payload


class JobService:
    async def enqueue(
        self,
        session: AsyncSession,
        name: str,
        *,
        payload: dict[str, object] | None = None,
        trigger: str = JobTrigger.MANUAL,
        dedupe_key: str | None = None,
        run_after: datetime | None = None,
        priority: int = 0,
        max_attempts: int | None = None,
        after_queue_id: int | None = None,
        actor_id: int | None = None,
        enqueued_by: str | None = None,
    ) -> JobQueueItem:
        """插入 pending 队列项。活跃 dedupe_key 与 After 父子项均幂等。

        调用方 payload 不得含 ``_trigger`` / ``_actor_id`` / ``_resume``，值须 JSON 可序列化。
        只 flush。并发下撞部分唯一索引时回滚嵌套 savepoint 再 SELECT 已有行。
        """
        descriptor = JOBS.get(name)
        trigger_value = _as_trigger(trigger)
        if payload is not None:
            _validate_enqueue_payload(name, payload)
        if after_queue_id is not None:
            existing_after = await self._after_child(session, after_queue_id, name)
            if existing_after is not None:
                return existing_after
        body: dict[str, object] = dict(payload) if payload is not None else {}
        body[_TRIGGER_KEY] = trigger_value
        if actor_id is not None:
            body[_ACTOR_KEY] = actor_id
        attempts = descriptor.max_attempts if max_attempts is None else max_attempts
        if attempts < 1:
            raise InvalidJobError("max_attempts 必须 ≥ 1", job_name=name, max_attempts=attempts)
        now = get_clock().now()
        if dedupe_key is not None:
            existing = await self._active_by_dedupe(session, dedupe_key)
            if existing is not None:
                return existing
        item = JobQueueItem(
            job_name=name,
            payload=body,
            dedupe_key=dedupe_key,
            after_queue_id=after_queue_id,
            state=JobState.PENDING,
            priority=priority,
            run_after=now if run_after is None else run_after,
            attempts=0,
            max_attempts=attempts,
            enqueued_by=enqueued_by,
            created_at=now,
            updated_at=now,
        )
        try:
            async with session.begin_nested():
                session.add(item)
                await session.flush()
        except IntegrityError:
            if item in session:
                session.expunge(item)
            if after_queue_id is not None:
                raced_after = await self._after_child(session, after_queue_id, name)
                if raced_after is not None:
                    return raced_after
            if dedupe_key is None:
                raise
            raced = await self._active_by_dedupe(session, dedupe_key)
            if raced is not None:
                return raced
            raise
        return item

    async def claim(
        self, session: AsyncSession, *, worker_id: str
    ) -> tuple[JobQueueItem, JobRun] | None:
        """``FOR UPDATE SKIP LOCKED`` 领一条到期 pending。没有则 None。只 flush。

        顺序：``priority DESC``, ``run_after``, ``id``。预期在 ``session_scope`` 里调用。
        """
        now = get_clock().now()
        stmt = (
            select(JobQueueItem)
            .where(
                JobQueueItem.state == JobState.PENDING,
                JobQueueItem.run_after <= now,
                _runnable_in_recovery(JobQueueItem.job_name),
            )
            .order_by(
                JobQueueItem.priority.desc(),
                JobQueueItem.run_after,
                JobQueueItem.id,
            )
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        item = await session.scalar(stmt)
        if not isinstance(item, JobQueueItem):
            return None
        item.state = JobState.RUNNING
        item.locked_by = worker_id
        item.locked_at = now
        item.attempts += 1
        item.updated_at = now
        trigger = _as_trigger(item.payload.get(_TRIGGER_KEY, JobTrigger.MANUAL))
        run = JobRun(
            job_name=item.job_name,
            queue_id=item.id,
            trigger=trigger,
            status=JobRunStatus.RUNNING,
            attempt=item.attempts,
            worker_id=worker_id,
            heartbeat_at=now,
            started_at=now,
            actor_id=_as_actor_id(item.payload.get(_ACTOR_KEY)),
        )
        session.add(run)
        await session.flush()
        return item, run

    async def heartbeat(self, session: AsyncSession, run_id: int) -> None:
        """刷新 ``job_runs.heartbeat_at``。行不存在或已结束则忽略。只 flush。"""
        run = await session.get(JobRun, run_id)
        if run is None or run.status != JobRunStatus.RUNNING:
            return
        run.heartbeat_at = get_clock().now()
        await session.flush()

    async def save_progress(
        self, session: AsyncSession, run_id: int, progress: dict[str, object]
    ) -> None:
        """覆盖 ``job_runs.progress``。只 flush。"""
        run = await session.get(JobRun, run_id)
        if run is None:
            raise NotFoundError("运行记录不存在", run_id=run_id)
        run.progress = dict(progress)
        await session.flush()

    async def save_checkpoint(
        self, session: AsyncSession, run_id: int, data: dict[str, object]
    ) -> None:
        """覆盖 ``job_runs.checkpoint``。只 flush。"""
        run = await session.get(JobRun, run_id)
        if run is None:
            raise NotFoundError("运行记录不存在", run_id=run_id)
        run.checkpoint = dict(data)
        await session.flush()

    async def cancel_requested(self, session: AsyncSession, queue_id: int) -> bool:
        """``job_queue.cancel_requested_at`` 是否已设置。行不存在视为未取消。"""
        item = await session.get(JobQueueItem, queue_id)
        if item is None:
            return False
        return item.cancel_requested_at is not None

    async def complete(
        self,
        session: AsyncSession,
        item: JobQueueItem,
        run: JobRun,
        *,
        stats: dict[str, object] | None = None,
    ) -> None:
        """标成功并释放锁。run 已不在 running 则忽略。只 flush。

        预期在 ``session_scope`` 里调用。
        """
        if run.status != JobRunStatus.RUNNING:
            return
        now = get_clock().now()
        run.status = JobRunStatus.SUCCEEDED
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        if stats is not None:
            run.stats = dict(stats)
        item.state = JobState.DONE
        item.waiting_reason = None
        item.waiting_key = None
        _clear_lock(item)
        item.updated_at = now
        await self._enqueue_after(session, item, outcome="success")
        await session.flush()

    async def fail(
        self,
        session: AsyncSession,
        item: JobQueueItem,
        run: JobRun,
        *,
        error: str,
        descriptor: JobDescriptor,
    ) -> None:
        """标本次失败；未超 ``max_attempts`` 则按退避回队。只 flush。

        ``attempts`` 已在 claim 时加一。可恢复任务回队时带上 ``_resume``。
        预期在 ``session_scope`` 里调用。
        """
        if run.status != JobRunStatus.RUNNING:
            return
        now = get_clock().now()
        run.status = JobRunStatus.FAILED
        run.error = error
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        item.last_error = error
        item.updated_at = now
        if item.attempts >= item.max_attempts:
            item.state = JobState.FAILED
            await self._enqueue_after(session, item, outcome="failure")
            _clear_lock(item)
        else:
            item.state = JobState.PENDING
            item.run_after = now + timedelta(seconds=_backoff_seconds(descriptor, item.attempts))
            _carry_resume(item, run, descriptor)
            _clear_lock(item)
        await session.flush()

    async def skip_busy(
        self, session: AsyncSession, item: JobQueueItem, run: JobRun, *, delay_seconds: int
    ) -> None:
        """concurrency_key 未抢到，记 skipped 并回队，不消耗 attempts。只 flush。

        仅当 run 仍为 running 时生效。claim 已把 attempts +1，这里减回以免烧掉一次重试。
        """
        if run.status != JobRunStatus.RUNNING:
            return
        now = get_clock().now()
        run.status = JobRunStatus.SKIPPED
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        run.error = "busy"
        item.state = JobState.PENDING
        item.waiting_reason = None
        item.waiting_key = None
        item.attempts = max(item.attempts - 1, 0)
        item.run_after = now + timedelta(seconds=delay_seconds)
        _clear_lock(item)
        item.updated_at = now
        await session.flush()

    async def wait_for_capacity(
        self,
        session: AsyncSession,
        item: JobQueueItem,
        run: JobRun,
        *,
        reason: str,
        key: str,
    ) -> None:
        """同类容量或全局互斥未满足时进入 waiting，不消耗尝试次数。"""
        if run.status != JobRunStatus.RUNNING:
            return
        now = get_clock().now()
        run.status = JobRunStatus.SKIPPED
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        run.error = reason
        item.state = JobState.WAITING
        item.attempts = max(item.attempts - 1, 0)
        item.waiting_reason = reason
        item.waiting_key = key
        _clear_lock(item)
        item.updated_at = now
        await session.flush()

    async def promote_waiting(self, session: AsyncSession, queue_id: int) -> bool:
        """把已获得执行容量的 waiting 项安全转回 pending。"""
        stmt = (
            select(JobQueueItem)
            .where(JobQueueItem.id == queue_id, JobQueueItem.state == JobState.WAITING)
            .with_for_update(skip_locked=True)
        )
        item = await session.scalar(stmt)
        if not isinstance(item, JobQueueItem):
            return False
        now = get_clock().now()
        item.state = JobState.PENDING
        item.run_after = now
        item.waiting_reason = None
        item.waiting_key = None
        item.updated_at = now
        await session.flush()
        return True

    async def list_waiting(
        self, session: AsyncSession, *, limit: int = 100, offset: int = 0
    ) -> list[JobQueueItem]:
        """按优先级返回 waiting 项，供 worker 探测可用容量。"""
        stmt = (
            select(JobQueueItem)
            .where(
                JobQueueItem.state == JobState.WAITING, _runnable_in_recovery(JobQueueItem.job_name)
            )
            .order_by(JobQueueItem.priority.desc(), JobQueueItem.run_after, JobQueueItem.id)
            .offset(offset)
            .limit(limit)
        )
        return list((await session.scalars(stmt)).all())

    async def request_cancel(self, session: AsyncSession, queue_id: int) -> JobQueueItem:
        """pending / waiting 立即 cancelled；running 只打取消请求；已终态原样返回。只 flush。"""
        item = await self.get_queue_item(session, queue_id)
        if item.state in _TERMINAL_STATES:
            return item
        now = get_clock().now()
        if item.state in {JobState.PENDING, JobState.WAITING}:
            item.state = JobState.CANCELLED
            item.waiting_reason = None
            item.waiting_key = None
            await self._enqueue_after(session, item, outcome="cancelled")
        elif item.state == JobState.RUNNING:
            item.cancel_requested_at = now
        item.updated_at = now
        await session.flush()
        return item

    async def finish_cancelled(
        self, session: AsyncSession, item: JobQueueItem, run: JobRun
    ) -> None:
        """协作取消落地：run 与队列项都标 cancelled，释放锁。只 flush。"""
        if run.status != JobRunStatus.RUNNING:
            return
        now = get_clock().now()
        run.status = JobRunStatus.CANCELLED
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        item.state = JobState.CANCELLED
        item.waiting_reason = None
        item.waiting_key = None
        _clear_lock(item)
        item.updated_at = now
        await self._enqueue_after(session, item, outcome="cancelled")
        await session.flush()

    async def reap_stale(
        self,
        session: AsyncSession,
        *,
        stale_before: datetime,
        exclude_worker_id: str | None = None,
    ) -> int:
        """回收 running 的僵尸 run：标 interrupted，队列项按 attempts 回队或 failed。

        ``exclude_worker_id`` 为 None：只回收 ``heartbeat_at < stale_before`` 的 running（原行为）。
        传入时：回收所有 ``worker_id`` 为空或不等于该值的 running，不看心跳；
        本 worker 自己的在飞 run 不会被回收。``stale_before`` 在此分支不参与筛选。
        可恢复任务才把 checkpoint 写入 ``_resume``。返回打断的 run 数。只 flush。
        """
        if exclude_worker_id is None:
            stmt = select(JobRun).where(
                JobRun.status == JobRunStatus.RUNNING,
                JobRun.heartbeat_at < stale_before,
            )
        else:
            stmt = select(JobRun).where(
                JobRun.status == JobRunStatus.RUNNING,
                or_(JobRun.worker_id.is_(None), JobRun.worker_id != exclude_worker_id),
            )
        stmt = stmt.where(_runnable_in_recovery(JobRun.job_name))
        runs = list((await session.scalars(stmt)).all())
        now = get_clock().now()
        for run in runs:
            await self._interrupt_run(session, run, now=now)
        await session.flush()
        return len(runs)

    async def interrupt_running_for_worker(self, session: AsyncSession, worker_id: str) -> int:
        """停机：把本 worker 仍 running 的 run 标 interrupted 并回队/失败。只 flush。"""
        stmt = select(JobRun).where(
            JobRun.status == JobRunStatus.RUNNING,
            JobRun.worker_id == worker_id,
        )
        runs = list((await session.scalars(stmt)).all())
        now = get_clock().now()
        for run in runs:
            await self._interrupt_run(session, run, now=now)
        await session.flush()
        return len(runs)

    async def list_queue(
        self,
        session: AsyncSession,
        *,
        job_name: str | None = None,
        state: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[JobQueueItem]:
        """队列项，新的在前。只读。"""
        stmt = select(JobQueueItem).order_by(JobQueueItem.id.desc()).offset(offset).limit(limit)
        if job_name is not None:
            stmt = stmt.where(JobQueueItem.job_name == job_name)
        if state is not None:
            stmt = stmt.where(JobQueueItem.state == state)
        return list((await session.scalars(stmt)).all())

    async def list_runs(
        self,
        session: AsyncSession,
        *,
        job_name: str | None = None,
        queue_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[JobRun]:
        """运行历史，新的在前。只读。"""
        stmt = (
            select(JobRun)
            .order_by(JobRun.started_at.desc(), JobRun.id.desc())
            .offset(offset)
            .limit(limit)
        )
        if job_name is not None:
            stmt = stmt.where(JobRun.job_name == job_name)
        if queue_id is not None:
            stmt = stmt.where(JobRun.queue_id == queue_id)
        return list((await session.scalars(stmt)).all())

    async def get_run(self, session: AsyncSession, run_id: int) -> JobRun:
        run = await session.get(JobRun, run_id)
        if run is None:
            raise NotFoundError("运行记录不存在", run_id=run_id)
        return run

    async def get_queue_item(self, session: AsyncSession, queue_id: int) -> JobQueueItem:
        item = await session.get(JobQueueItem, queue_id)
        if item is None:
            raise NotFoundError("队列项不存在", queue_id=queue_id)
        return item

    async def retry(self, session: AsyncSession, queue_id: int) -> JobQueueItem:
        """把终态的同一行重置为 pending。pending/waiting/running 都不可重试。只 flush。"""
        item = await self.get_queue_item(session, queue_id)
        if item.state in _ACTIVE_STATES:
            raise InvalidJobError(
                "任务仍在执行或等待中，无法重试",
                queue_id=queue_id,
                state=item.state,
            )
        now = get_clock().now()
        item.state = JobState.PENDING
        item.attempts = 0
        item.run_after = now
        item.last_error = None
        item.cancel_requested_at = None
        item.waiting_reason = None
        item.waiting_key = None
        _clear_lock(item)
        item.updated_at = now
        try:
            async with session.begin_nested():
                await session.flush()
        except IntegrityError as exc:
            raise JobConflictError(
                "已有相同 dedupe_key 的活动任务",
                dedupe_key=item.dedupe_key,
            ) from exc
        return item

    async def count_queue_by_state(
        self, session: AsyncSession, *, job_name: str | None = None
    ) -> dict[str, int]:
        """按 ``state`` 聚合队列项数量。只读。"""
        stmt = select(JobQueueItem.state, func.count()).group_by(JobQueueItem.state)
        if job_name is not None:
            stmt = stmt.where(JobQueueItem.job_name == job_name)
        rows = (await session.execute(stmt)).all()
        counts = {item.value: 0 for item in JobState}
        for state, total in rows:
            counts[str(state)] = int(total)
        return counts

    async def list_queue_page(
        self,
        session: AsyncSession,
        *,
        job_name: str | None = None,
        state: str | None = None,
        exclude_names: Sequence[str] | None = None,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[JobQueueItem]:
        """队列项，新的在前。``before_id`` 为上一页最后一项 id（不含）。只读。"""
        stmt = select(JobQueueItem).order_by(JobQueueItem.id.desc()).limit(limit)
        if job_name is not None:
            stmt = stmt.where(JobQueueItem.job_name == job_name)
        if state is not None:
            stmt = stmt.where(JobQueueItem.state == state)
        if exclude_names:
            stmt = stmt.where(JobQueueItem.job_name.not_in(tuple(exclude_names)))
        if before_id is not None:
            stmt = stmt.where(JobQueueItem.id < before_id)
        return list((await session.scalars(stmt)).all())

    async def list_runs_page(
        self,
        session: AsyncSession,
        *,
        job_name: str | None = None,
        status: str | None = None,
        exclude_names: Sequence[str] | None = None,
        before: tuple[datetime, int] | None = None,
        limit: int = 50,
    ) -> list[JobRun]:
        """运行历史，新的在前。``before`` 为上一页最后一项 ``(started_at, id)``（不含）。只读。"""
        stmt = select(JobRun).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(limit)
        if job_name is not None:
            stmt = stmt.where(JobRun.job_name == job_name)
        if status is not None:
            stmt = stmt.where(JobRun.status == status)
        if exclude_names:
            stmt = stmt.where(JobRun.job_name.not_in(tuple(exclude_names)))
        if before is not None:
            started_at, run_id = before
            stmt = stmt.where(
                or_(
                    JobRun.started_at < started_at,
                    and_(JobRun.started_at == started_at, JobRun.id < run_id),
                )
            )
        return list((await session.scalars(stmt)).all())

    async def latest_runs_by_name(
        self, session: AsyncSession, *, names: Sequence[str]
    ) -> dict[str, JobRun]:
        """每个任务名最近一次 run。只读。空 ``names`` 不查库。"""
        if not names:
            return {}
        stmt = (
            select(JobRun)
            .distinct(JobRun.job_name)
            .where(JobRun.job_name.in_(tuple(names)))
            .order_by(JobRun.job_name.asc(), JobRun.started_at.desc(), JobRun.id.desc())
        )
        runs = list((await session.scalars(stmt)).all())
        return {run.job_name: run for run in runs}

    async def _active_by_dedupe(
        self, session: AsyncSession, dedupe_key: str
    ) -> JobQueueItem | None:
        stmt = select(JobQueueItem).where(
            JobQueueItem.dedupe_key == dedupe_key,
            JobQueueItem.state.in_(_ACTIVE_STATES),
        )
        item = await session.scalar(stmt)
        if not isinstance(item, JobQueueItem):
            return None
        return item

    async def _after_child(
        self, session: AsyncSession, after_queue_id: int, job_name: str
    ) -> JobQueueItem | None:
        stmt = select(JobQueueItem).where(
            JobQueueItem.after_queue_id == after_queue_id,
            JobQueueItem.job_name == job_name,
        )
        item = await session.scalar(stmt)
        return item if isinstance(item, JobQueueItem) else None

    async def _enqueue_after(
        self,
        session: AsyncSession,
        item: JobQueueItem,
        *,
        outcome: str,
    ) -> None:
        """在前置任务终态事务中为匹配的 After 描述符入队一次。"""
        for descriptor in JOBS.descriptors(include_hidden=True):
            if descriptor.after != item.job_name:
                continue
            if descriptor.after_condition != "always" and descriptor.after_condition != outcome:
                continue
            await self.enqueue(
                session,
                descriptor.name,
                trigger=JobTrigger.AFTER,
                dedupe_key=f"after:{item.id}:{descriptor.name}",
                after_queue_id=item.id,
                enqueued_by=f"after:{item.id}",
            )

    async def _interrupt_run(self, session: AsyncSession, run: JobRun, *, now: datetime) -> None:
        if run.status != JobRunStatus.RUNNING:
            return
        run.status = JobRunStatus.INTERRUPTED
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        if run.queue_id is None:
            return
        item = await session.get(JobQueueItem, run.queue_id)
        if item is None or item.state != JobState.RUNNING:
            return
        descriptor = _descriptor_or_default(item.job_name, max_attempts=item.max_attempts)
        if item.attempts < item.max_attempts:
            item.state = JobState.PENDING
            item.run_after = now + timedelta(seconds=_backoff_seconds(descriptor, item.attempts))
            _carry_resume(item, run, descriptor)
            _clear_lock(item)
        else:
            item.state = JobState.FAILED
            if not item.last_error:
                item.last_error = "interrupted"
            await self._enqueue_after(session, item, outcome="failure")
            _clear_lock(item)
        item.updated_at = now
