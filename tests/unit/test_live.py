"""In-process live hub."""

from __future__ import annotations

import asyncio

import pytest

from meridian.api.v1 import live as live_mod
from meridian.core.live import publish, subscribe, unsubscribe

pytestmark = pytest.mark.unit


async def test_publish_delivers_kinds_to_subscriber() -> None:
    queue = subscribe(7)
    other = subscribe(8)
    try:
        publish(7, ("events", "tasks"))
        assert (await queue.get()).kinds == ("events", "tasks")
        assert other.empty()
        publish(7, ("plugin_example_ping",))
        assert (await queue.get()).kinds == ("plugin_example_ping",)
    finally:
        unsubscribe(7, queue)
        unsubscribe(8, other)


async def test_sse_stops_when_session_revoked(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed = True

    async def current(*_args: object) -> bool:
        return allowed

    monkeypatch.setattr(live_mod, "_session_current", current)
    monkeypatch.setattr(live_mod, "_HEARTBEAT_SECONDS", 0.05)

    chunks: list[str] = []

    async def consume() -> None:
        async for chunk in live_mod._sse(object(), 7, 0):
            chunks.append(chunk)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0)
    publish(7, ("events",))
    await asyncio.sleep(0.02)
    allowed = False
    publish(7, ("tasks",))
    await asyncio.wait_for(task, timeout=1)
    assert chunks == ['data: {"kinds": ["events"], "notifications": []}\n\n']
