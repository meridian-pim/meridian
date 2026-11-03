"""进程内任务 worker：领取、心跳、回收僵尸、优雅停止。

cron 只入队；本模块才执行 handler。``settings.scheduler_enabled`` 为假时
调用方不应 start（TestClient / 集成测试）。
"""

from __future__ import annotations

import asyncio
import os
import socket
import traceback
import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from meridian.core.clock import get_clock
from meridian.core.config import Settings
from meridian.core.errors import NotFoundError, UnknownJobError
from meridian.core.job_registry import JOBS, JobDescriptor
from meridian.core.logging import bind_request_context, clear_request_context, get_logger
from meridian.db.session import create_unpooled_engine, session_scope
from meridian.domain.app_settings.service import AppSettingsService, cached_snapshot
from meridian.domain.jobs.service import JobService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import get_handler
from meridian.jobs.lock import execution_locks
from meridian.plugins.names import plugin_id_from_job_name

log = get_logger(__name__)

_process_worker_id: str | None = None
_active_worker: JobWorker | None = None
_factory: async_sessionmaker[AsyncSession] | None = None
_boot_settings: Settings | None = None


def worker_id() -> str:
    """本进程 worker 标识：hostname:pid:shortuuid，进程内只算一次。"""
    global _process_worker_id
    if _process_worker_id is None:
        short = uuid.uuid4().hex[:8]
        _process_worker_id = f"{socket.gethostname()}:{os.getpid()}:{short}"
    return _process_worker_id


def bind_worker_deps(
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """lifespan / JobWorker 登记本进程 Settings 与 session factory。"""
    global _factory, _boot_settings
    _boot_settings = settings
    _factory = factory


def get_active_worker() -> JobWorker | None:
    """本进程已 start 的 worker；``stop`` 后为 ``None``。"""
    return _active_worker


class JobWorker:
    def __init__(
        self,
        settings: Settings,
        factory: async_sessionmaker[AsyncSession],
    ) -> None:
        bind_worker_deps(settings, factory)
        self._settings = settings
        self._factory = factory
        engine = factory.kw.get("bind")
        if not isinstance(engine, AsyncEngine):
            raise TypeError("JobWorker 的 session factory 必须绑定到 AsyncEngine")
        # 锁连接独立于应用连接池，避免长任务占住连接后使小连接池无法处理任务自身的 SQL。
        self._lock_engine = create_unpooled_engine(engine.url)
        self._worker_id = worker_id()
        self._stopping = False
        self._in_flight: dict[int, int] = {}
        self._in_flight_tasks: set[asyncio.Task[None]] = set()
        self._idle = asyncio.Event()
        self._idle.set()
        self._poll_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._reaper_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """启动时回收他进程僵尸，再拉起领取、心跳与 reaper 循环。"""
        global _active_worker
        import meridian.jobs.tasks  # noqa: F401

        JOBS.validate_dependencies()

        self._stopping = False
        async with session_scope(self._factory) as session:
            runtime = await AppSettingsService().get_snapshot(session)
            cutoff = get_clock().now() - timedelta(seconds=runtime.jobs.heartbeat_stale_seconds)
            reaped = await JobService().reap_stale(
                session,
                stale_before=cutoff,
                exclude_worker_id=self._worker_id,
            )
            if reaped:
                log.info("meridian.jobs.worker.reaped", count=reaped)
        _active_worker = self
        self._poll_task = asyncio.create_task(self._poll_loop(), name="jobs-poll")
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="jobs-heartbeat")
        self._reaper_task = asyncio.create_task(self._reaper_loop(), name="jobs-reaper")
        log.info("meridian.jobs.worker.started", worker_id=self._worker_id)

    async def stop(self) -> None:
        """停止领取 → 通知取消 → 等宽限 → 取消仍在飞的 execute → 剩余标 interrupted。"""
        global _active_worker
        self._stopping = True
        await self._cancel_loop(self._poll_task)
        self._poll_task = None
        service = JobService()
        queue_ids = set(self._in_flight.values())
        if queue_ids:
            async with session_scope(self._factory) as session:
                for queue_id in queue_ids:
                    try:
                        await service.request_cancel(session, queue_id)
                    except NotFoundError:
                        continue
        grace = float(cached_snapshot().jobs.shutdown_grace_seconds)
        try:
            async with asyncio.timeout(grace):
                await self._idle.wait()
        except TimeoutError:
            log.warning(
                "meridian.jobs.worker.stop_timeout",
                in_flight=len(self._in_flight),
                grace_seconds=grace,
            )
        leftover_tasks = [task for task in self._in_flight_tasks if not task.done()]
        if leftover_tasks:
            for task in leftover_tasks:
                task.cancel()
            await asyncio.gather(*leftover_tasks, return_exceptions=True)
        async with session_scope(self._factory) as session:
            leftover = await service.interrupt_running_for_worker(session, self._worker_id)
            if leftover:
                log.warning("meridian.jobs.worker.interrupted_leftover", count=leftover)
        await self._cancel_loop(self._heartbeat_task)
        self._heartbeat_task = None
        await self._cancel_loop(self._reaper_task)
        self._reaper_task = None
        if _active_worker is self:
            _active_worker = None
        await self._lock_engine.dispose()
        log.info("meridian.jobs.worker.stopped", worker_id=self._worker_id)

    async def _poll_loop(self) -> None:
        while not self._stopping:
            runtime = cached_snapshot()
            poll = float(runtime.jobs.worker_poll_seconds)
            if not self._settings.scheduler_enabled:
                await asyncio.sleep(poll)
                continue
            if len(self._in_flight_tasks) >= runtime.jobs.worker_concurrency:
                await asyncio.sleep(poll)
                continue
            try:
                await self._wake_waiting(runtime.jobs.worker_concurrency)
                claimed = await self._try_claim()
            except Exception:
                log.exception("meridian.jobs.worker.claim_failed")
                await asyncio.sleep(poll)
                continue
            if claimed is None:
                await asyncio.sleep(poll)
                continue
            queue_id, run_id = claimed
            self._idle.clear()
            self._in_flight[run_id] = queue_id
            task = asyncio.create_task(
                self._execute(queue_id, run_id),
                name=f"job-run-{run_id}",
            )
            self._in_flight_tasks.add(task)
            task.add_done_callback(self._on_execute_done)

    async def _wake_waiting(self, worker_concurrency: int) -> None:
        """有执行名额时，将全局和同类容量已恢复的 waiting 项转回 pending。"""
        service = JobService()
        offset = 0
        page_size = 100
        while True:
            async with session_scope(self._factory) as session:
                rows = await service.list_waiting(session, limit=page_size, offset=offset)
                candidates = [(row.id, row.job_name, dict(row.payload)) for row in rows]
                if not candidates:
                    return

                for queue_id, job_name, payload in candidates:
                    try:
                        descriptor = JOBS.get(job_name)
                    except UnknownJobError:
                        promoted = await service.promote_waiting(session, queue_id)
                        if promoted:
                            log.warning(
                                "meridian.jobs.worker.waking_unknown_job",
                                queue_id=queue_id,
                                job=job_name,
                            )
                            return
                        continue

                    async with execution_locks(
                        session,
                        descriptor,
                        payload,
                        worker_concurrency=worker_concurrency,
                        include_resource_lock=False,
                    ) as lock_attempt:
                        if not lock_attempt.acquired:
                            continue
                        promoted = await service.promote_waiting(session, queue_id)
                    if promoted:
                        log.info(
                            "meridian.jobs.worker.waiting_promoted",
                            queue_id=queue_id,
                            job=job_name,
                        )
                        return

            if len(candidates) < page_size:
                return
            offset += len(candidates)

    async def _heartbeat_loop(self) -> None:
        while not self._stopping:
            try:
                async with session_scope(self._factory) as session:
                    runtime = await AppSettingsService().get_snapshot(session)
                    run_ids = list(self._in_flight)
                    if run_ids:
                        service = JobService()
                        for run_id in run_ids:
                            await service.heartbeat(session, run_id)
            except Exception:
                log.exception("meridian.jobs.worker.heartbeat_failed")
                runtime = cached_snapshot()
            interval = min(10.0, max(1.0, runtime.jobs.heartbeat_stale_seconds / 3.0))
            try:
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                raise

    async def _reaper_loop(self) -> None:
        """刷新快照缓存，并回收他进程僵尸 run。"""
        while not self._stopping:
            interval = float(cached_snapshot().jobs.reaper_interval_seconds)
            try:
                async with session_scope(self._factory) as session:
                    runtime = await AppSettingsService().get_snapshot(session)
                    cutoff = get_clock().now() - timedelta(
                        seconds=runtime.jobs.heartbeat_stale_seconds
                    )
                    reaped = await JobService().reap_stale(
                        session,
                        stale_before=cutoff,
                        exclude_worker_id=self._worker_id,
                    )
                    if reaped:
                        log.info("meridian.jobs.worker.reaped", count=reaped)
                    interval = float(runtime.jobs.reaper_interval_seconds)
            except Exception:
                log.exception("meridian.jobs.worker.reaper_failed")
            try:
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                raise

    async def _try_claim(self) -> tuple[int, int] | None:
        if self._stopping:
            return None
        async with session_scope(self._factory) as session:
            claimed = await JobService().claim(session, worker_id=self._worker_id)
            if claimed is None:
                return None
            item, run = claimed
            log.info(
                "meridian.jobs.worker.claimed",
                job=item.job_name,
                queue_id=item.id,
                run_id=run.id,
            )
            return item.id, run.id

    async def _execute(self, queue_id: int, run_id: int) -> None:
        service = JobService()
        descriptor: JobDescriptor | None = None
        try:
            async with session_scope(self._factory) as session:
                item = await service.get_queue_item(session, queue_id)
                job_name = item.job_name
                payload = dict(item.payload)
                job_desc = JOBS.get(job_name)
            descriptor = job_desc
            ctx_bind: dict[str, object] = {
                "job_name": job_name,
                "run_id": run_id,
                "source": "system",
            }
            plugin_id = plugin_id_from_job_name(job_name)
            if plugin_id is not None:
                ctx_bind["source"] = "plugin"
                ctx_bind["plugin_id"] = plugin_id
            bind_request_context(**ctx_bind)
            ctx = JobContext(
                factory=self._factory,
                run_id=run_id,
                queue_id=queue_id,
                worker_id=self._worker_id,
                job_name=job_name,
                payload=payload,
                descriptor=job_desc,
            )
            handler = get_handler(job_name)
            # 锁连接来自 NullPool，handler 的业务会话仍使用应用连接池。
            async with (
                self._lock_engine.connect() as lock_connection,
                execution_locks(
                    lock_connection,
                    job_desc,
                    payload,
                    worker_concurrency=cached_snapshot().jobs.worker_concurrency,
                ) as lock_attempt,
            ):
                if not lock_attempt.acquired:
                    await lock_connection.commit()
                    if lock_attempt.reason in {"global_exclusive", "max_concurrent_runs"}:
                        async with session_scope(self._factory) as session:
                            item = await service.get_queue_item(session, queue_id)
                            run = await service.get_run(session, run_id)
                            await service.wait_for_capacity(
                                session,
                                item,
                                run,
                                reason=lock_attempt.reason,
                                key=lock_attempt.key or job_name,
                            )
                        log.info(
                            "meridian.jobs.worker.waiting",
                            job=job_name,
                            run_id=run_id,
                            reason=lock_attempt.reason,
                        )
                    else:
                        delay = int(cached_snapshot().jobs.lock_retry_seconds)
                        async with session_scope(self._factory) as session:
                            item = await service.get_queue_item(session, queue_id)
                            run = await service.get_run(session, run_id)
                            await service.skip_busy(session, item, run, delay_seconds=delay)
                        log.info(
                            "meridian.jobs.worker.skipped",
                            job=job_name,
                            run_id=run_id,
                            reason=lock_attempt.reason,
                        )
                    return

                # Session-level advisory locks survive COMMIT; keep the same physical connection
                # checked out so the matching unlock cannot run on another pooled connection.
                await lock_connection.commit()
                timeout_seconds = job_desc.timeout_seconds
                if timeout_seconds is None and not job_desc.parallel:
                    timeout_seconds = cached_snapshot().jobs.default_timeout_seconds
                try:
                    if timeout_seconds is None:
                        await handler(ctx)
                    else:
                        timeout_cm = asyncio.timeout(timeout_seconds)
                        try:
                            async with timeout_cm:
                                await handler(ctx)
                        except TimeoutError:
                            if timeout_cm.expired():
                                await self._fail_run(
                                    service, queue_id, run_id, "timed out", job_desc
                                )
                                log.warning(
                                    "meridian.jobs.worker.timed_out",
                                    job=job_name,
                                    run_id=run_id,
                                    timeout_seconds=timeout_seconds,
                                )
                                return
                            raise
                except Exception:
                    error = traceback.format_exc()
                    await self._fail_run(service, queue_id, run_id, error, job_desc)
                    log.exception("meridian.jobs.worker.failed", job=job_name, run_id=run_id)
                    return
                async with session_scope(self._factory) as session:
                    item = await service.get_queue_item(session, queue_id)
                    run = await service.get_run(session, run_id)
                    if await service.cancel_requested(session, queue_id):
                        await service.finish_cancelled(session, item, run)
                        log.info(
                            "meridian.jobs.worker.cancelled",
                            job=job_name,
                            run_id=run_id,
                        )
                    else:
                        await service.complete(session, item, run)
                        log.info(
                            "meridian.jobs.worker.succeeded",
                            job=job_name,
                            run_id=run_id,
                        )
        except UnknownJobError as exc:
            log.error("meridian.jobs.worker.unknown_job", queue_id=queue_id, error=str(exc))
            await self._fail_unknown(service, queue_id, run_id, str(exc))
        except NotFoundError:
            log.warning("meridian.jobs.worker.missing_row", queue_id=queue_id, run_id=run_id)
        except asyncio.CancelledError:
            log.info(
                "meridian.jobs.worker.execute_cancelled",
                queue_id=queue_id,
                run_id=run_id,
            )
            raise
        except Exception:
            error = traceback.format_exc()
            log.exception(
                "meridian.jobs.worker.execute_crashed",
                queue_id=queue_id,
                run_id=run_id,
            )
            if descriptor is not None:
                await self._fail_run(service, queue_id, run_id, error, descriptor)
            else:
                await self._fail_unknown(service, queue_id, run_id, error)
        finally:
            clear_request_context()
            self._in_flight.pop(run_id, None)

    async def _fail_run(
        self,
        service: JobService,
        queue_id: int,
        run_id: int,
        error: str,
        descriptor: JobDescriptor,
    ) -> None:
        async with session_scope(self._factory) as session:
            item = await service.get_queue_item(session, queue_id)
            run = await service.get_run(session, run_id)
            await service.fail(session, item, run, error=error, descriptor=descriptor)

    async def _fail_unknown(
        self, service: JobService, queue_id: int, run_id: int, error: str
    ) -> None:
        async with session_scope(self._factory) as session:
            try:
                item = await service.get_queue_item(session, queue_id)
                run = await service.get_run(session, run_id)
            except NotFoundError:
                return
            dummy = JobDescriptor(
                name=item.job_name,
                title=item.job_name,
                description="",
                max_attempts=item.max_attempts,
            )
            await service.fail(session, item, run, error=error, descriptor=dummy)

    def _on_execute_done(self, task: asyncio.Task[None]) -> None:
        self._in_flight_tasks.discard(task)
        if not self._in_flight_tasks:
            self._idle.set()
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            log.error("meridian.jobs.worker.execute_crashed", error=str(exc))

    @staticmethod
    async def _cancel_loop(task: asyncio.Task[None] | None) -> None:
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return
