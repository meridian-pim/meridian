"""为设备客户端提供进程内提醒队列与确认机制。"""

from __future__ import annotations

import builtins
from asyncio import Condition, Event, get_running_loop, wait_for
from collections import OrderedDict, deque
from contextlib import suppress
from dataclasses import dataclass, field

_ACK_TIMEOUT_SECONDS = 20
_MAX_PENDING_PER_USER = 100
_MAX_COMPLETED_IDS = 4_096


class ReminderDeliveryError(RuntimeError):
    """设备客户端提醒投递失败。"""


@dataclass(slots=True)
class PendingReminder:
    """等待 设备客户端确认的一条提醒。"""

    user_id: int
    notification_id: str
    type_id: str
    title: str
    body: str
    tag: str | None
    acknowledged: Event = field(default_factory=Event, repr=False)
    delivered_to_client: bool = False


class ReminderBroker:
    """通过 SSE 分发提醒，并以客户端 ACK 结果结束宿主 outbox 投递。"""

    def __init__(self) -> None:
        self._conditions: dict[int, Condition] = {}
        self._queues: dict[int, deque[PendingReminder]] = {}
        self._pending: dict[tuple[int, str], PendingReminder] = {}
        self._completed: OrderedDict[tuple[int, str], None] = OrderedDict()

    async def deliver(
        self,
        *,
        user_id: int,
        notification_id: str,
        type_id: str,
        title: str,
        body: str,
        tag: str | None,
    ) -> None:
        """排队发送提醒，等待客户端确认或在超时后抛出可重试错误。"""
        key = (user_id, notification_id)
        condition = self._condition(user_id)
        async with condition:
            if key in self._completed:
                return
            pending = self._pending.get(key)
            if pending is None:
                queue = self._queues.setdefault(user_id, deque())
                if len(queue) >= _MAX_PENDING_PER_USER:
                    raise ReminderDeliveryError("该用户有过多未确认的提醒")
                pending = PendingReminder(
                    user_id=user_id,
                    notification_id=notification_id,
                    type_id=type_id,
                    title=title,
                    body=body,
                    tag=tag,
                )
                self._pending[key] = pending
                queue.append(pending)
                condition.notify_all()

        try:
            await wait_for(
                pending.acknowledged.wait(),
                timeout=_ACK_TIMEOUT_SECONDS,
            )
        except builtins.TimeoutError as exc:
            if not pending.acknowledged.is_set():
                raise ReminderDeliveryError("设备客户端未及时确认提醒") from exc
        finally:
            async with condition:
                if self._pending.get(key) is pending:
                    del self._pending[key]
                if pending.acknowledged.is_set():
                    self._remember_completed(key)
                else:
                    remaining_queue = self._queues.get(user_id)
                    if remaining_queue is not None:
                        with suppress(ValueError):
                            remaining_queue.remove(pending)

    async def next_for_user(
        self,
        user_id: int,
        *,
        wait_seconds: float,
    ) -> PendingReminder | None:
        """只查看队首，失效连接不能抢走其他连接的提醒。"""
        condition = self._condition(user_id)
        deadline = get_running_loop().time() + max(0.0, wait_seconds)
        async with condition:
            queue = self._queues.setdefault(user_id, deque())
            while True:
                while queue:
                    pending = queue[0]
                    if self._pending.get((user_id, pending.notification_id)) is pending:
                        return pending
                    queue.popleft()
                remaining = deadline - get_running_loop().time()
                if remaining <= 0:
                    return None
                try:
                    await wait_for(condition.wait(), timeout=remaining)
                except builtins.TimeoutError:
                    return None

    def claim(self, pending: PendingReminder) -> bool:
        """同一事件循环内，复核授权之后、yield 之前原子领取待发提醒。"""
        queue = self._queues.get(pending.user_id)
        if not queue or queue[0] is not pending:
            return False
        queue.popleft()
        pending.delivered_to_client = True
        return True

    async def acknowledge(self, user_id: int, notification_id: str) -> bool:
        """确认已经发送给当前用户的提醒；重复确认也会成功。"""
        key = (user_id, notification_id)
        condition = self._condition(user_id)
        async with condition:
            if key in self._completed:
                return True
            pending = self._pending.get(key)
            if pending is None or not pending.delivered_to_client:
                return False
            pending.acknowledged.set()
            condition.notify_all()
            return True

    def _condition(self, user_id: int) -> Condition:
        return self._conditions.setdefault(user_id, Condition())

    def _remember_completed(self, key: tuple[int, str]) -> None:
        self._completed[key] = None
        self._completed.move_to_end(key)
        while len(self._completed) > _MAX_COMPLETED_IDS:
            self._completed.popitem(last=False)
