"""In-process live-refresh fan-out."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from meridian.core.logging import get_logger

# 一等：events / tasks / contacts / collections / time / tags。
# 插件：plugin_<id>_...。publish 与 SSE 都按字符串下发，不要丢插件 kind。
type Kind = str
type Notification = dict[str, Any]

log = get_logger(__name__)
_SUBSCRIBER_QUEUE_SIZE = 128


@dataclass(frozen=True, slots=True)
class LiveMessage:
    """一次 live 事件，兼容数据失效 kind 并承载提醒通知。"""

    kinds: tuple[Kind, ...] = ()
    notifications: tuple[Notification, ...] = ()


# ponytail: in-process hub, cross-process bus if multi-worker
_subscribers: dict[int, set[asyncio.Queue[LiveMessage]]] = {}


def subscribe(user_id: int) -> asyncio.Queue[LiveMessage]:
    """订阅指定用户的实时事件；队列满时保留最新的 128 条事件。"""
    queue: asyncio.Queue[LiveMessage] = asyncio.Queue(maxsize=_SUBSCRIBER_QUEUE_SIZE)
    _subscribers.setdefault(user_id, set()).add(queue)
    return queue


def unsubscribe(user_id: int, queue: asyncio.Queue[LiveMessage]) -> None:
    """移除指定用户的实时事件订阅。"""
    buckets = _subscribers.get(user_id)
    if buckets is None:
        return
    buckets.discard(queue)
    if not buckets:
        del _subscribers[user_id]


def publish(user_id: int, kinds: Sequence[Kind]) -> None:
    """向该用户所有本进程 SSE 订阅者发布数据刷新 kind。"""
    if not kinds:
        return
    payload = LiveMessage(kinds=tuple(kinds))
    for queue in tuple(_subscribers.get(user_id, ())):
        _enqueue_latest(user_id, queue, payload)


def publish_notifications(user_id: int, notifications: Sequence[Notification]) -> None:
    """向该用户当前连接的 SSE 客户端发布提醒通知。"""
    if not notifications:
        return
    payload = LiveMessage(notifications=tuple(notifications))
    for queue in tuple(_subscribers.get(user_id, ())):
        _enqueue_latest(user_id, queue, payload)


def _enqueue_latest(
    user_id: int,
    queue: asyncio.Queue[LiveMessage],
    payload: LiveMessage,
) -> None:
    """队列已满时丢弃最旧事件，避免慢速 SSE 客户端无限占用内存。"""
    if queue.full():
        try:
            dropped = queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        else:
            log.warning(
                "meridian.live.subscriber_queue_overflow",
                user_id=user_id,
                dropped_notifications=bool(dropped.notifications),
            )
    queue.put_nowait(payload)
