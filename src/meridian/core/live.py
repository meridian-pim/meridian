"""In-process live-refresh fan-out."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Literal

Kind = Literal["events", "tasks", "contacts", "collections", "time", "tags"]

# ponytail: in-process hub, cross-process bus if multi-worker
_subscribers: dict[int, set[asyncio.Queue[tuple[Kind, ...]]]] = {}


def subscribe(user_id: int) -> asyncio.Queue[tuple[Kind, ...]]:
    queue: asyncio.Queue[tuple[Kind, ...]] = asyncio.Queue()
    _subscribers.setdefault(user_id, set()).add(queue)
    return queue


def unsubscribe(user_id: int, queue: asyncio.Queue[tuple[Kind, ...]]) -> None:
    buckets = _subscribers.get(user_id)
    if buckets is None:
        return
    buckets.discard(queue)
    if not buckets:
        del _subscribers[user_id]


def publish(user_id: int, kinds: Sequence[Kind]) -> None:
    if not kinds:
        return
    payload = tuple(kinds)
    for queue in tuple(_subscribers.get(user_id, ())):
        queue.put_nowait(payload)
