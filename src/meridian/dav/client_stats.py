"""DAV 热路径上的进程内 User-Agent 计数器。

每请求只做一次字典累加；由周期性 / 管理端读取 / 停机 刷入 ``dav_client_stats``。
写库失败只打日志，绝不打断 DAV 响应。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.clock import get_clock
from meridian.core.logging import get_logger
from meridian.domain.dav_clients.service import (
    MAX_CARDINALITY,
    OVERFLOW_UA,
    DavClientStatsService,
    normalize_user_agent,
)

log = get_logger("meridian.dav")

FLUSH_INTERVAL_SECONDS = 5.0
FLUSH_HIT_THRESHOLD = 128


@dataclass(slots=True)
class _Hit:
    count: int
    last_seen: datetime


class ClientStatsAggregator:
    """单 worker / 单事件循环下的无锁累加器（await 点之外交换缓冲区）。"""

    def __init__(self) -> None:
        self._hits: dict[str, _Hit] = {}
        self._pending = 0
        self._factory: async_sessionmaker[AsyncSession] | None = None
        self._flush_task: asyncio.Task[None] | None = None
        self._last_flush_at = 0.0

    def bind(self, factory: async_sessionmaker[AsyncSession] | None) -> None:
        self._factory = factory
        if self._last_flush_at == 0.0:
            self._last_flush_at = time.monotonic()

    def reset(self) -> None:
        """测试用：丢掉未刷盘计数。不解除 factory 绑定。"""
        self._hits = {}
        self._pending = 0
        self._last_flush_at = 0.0

    def buffer_snapshot(self) -> dict[str, int]:
        """测试用：当前未刷盘的 UA → 次数。"""
        return {key: hit.count for key, hit in self._hits.items()}

    def record(self, user_agent: str | None) -> None:
        """同步、无 IO。基数到顶的新 UA 并入 overflow。"""
        key = normalize_user_agent(user_agent)
        hits = self._hits
        now = get_clock().now()
        if key not in hits and len(hits) >= MAX_CARDINALITY:
            key = OVERFLOW_UA
        existing = hits.get(key)
        if existing is None:
            hits[key] = _Hit(count=1, last_seen=now)
        else:
            existing.count += 1
            existing.last_seen = now
        self._pending += 1
        self._maybe_schedule()

    def _maybe_schedule(self) -> None:
        if self._factory is None:
            return
        if self._flush_task is not None and not self._flush_task.done():
            return
        elapsed = time.monotonic() - self._last_flush_at
        due = self._pending >= FLUSH_HIT_THRESHOLD or elapsed >= FLUSH_INTERVAL_SECONDS
        if not due:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._flush_task = loop.create_task(self._flush_safe())

    async def _flush_safe(self) -> None:
        try:
            await self.flush()
        except Exception as exc:
            log.warning("meridian.dav.client_stats_flush_failed", error=str(exc))

    async def flush(self) -> None:
        """用绑定的 factory 开短事务刷盘。未绑定则把缓冲留在内存。"""
        factory = self._factory
        if factory is None:
            return
        from meridian.db.session import session_scope

        async with session_scope(factory) as session:
            await self.flush_into(session)

    async def flush_into(self, session: AsyncSession) -> None:
        """把当前缓冲写入调用方 session（只 flush，由调用方 commit）。"""
        buf, self._hits = self._hits, {}
        self._pending = 0
        if not buf:
            self._last_flush_at = time.monotonic()
            return
        hits = {key: (hit.count, hit.last_seen) for key, hit in buf.items()}
        try:
            await DavClientStatsService().apply_hits(session, hits)
        except Exception:
            self._merge_back(buf)
            raise
        self._last_flush_at = time.monotonic()

    def _merge_back(self, buf: dict[str, _Hit]) -> None:
        current = self._hits
        for key, hit in buf.items():
            existing = current.get(key)
            if existing is None and len(current) >= MAX_CARDINALITY:
                key = OVERFLOW_UA
                existing = current.get(key)
            if existing is None:
                current[key] = hit
            else:
                existing.count += hit.count
                if hit.last_seen > existing.last_seen:
                    existing.last_seen = hit.last_seen
        self._pending = sum(item.count for item in current.values())


_aggregator = ClientStatsAggregator()


def get_aggregator() -> ClientStatsAggregator:
    return _aggregator


def bind_session_factory(factory: Any) -> None:
    _aggregator.bind(factory)


def record_hit(user_agent: str | None) -> None:
    _aggregator.record(user_agent)


async def flush_client_stats() -> None:
    await _aggregator.flush()


async def flush_client_stats_into(session: AsyncSession) -> None:
    await _aggregator.flush_into(session)


def reset_client_stats() -> None:
    _aggregator.reset()
