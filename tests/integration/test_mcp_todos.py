"""MCP todo tools：CRUD、完成、视图搜索、幂等与历史。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import FrozenClock, set_clock
from tests.integration.conftest import mcp_call, mcp_structured, parse_mcp_http

pytestmark = pytest.mark.integration

_UPCOMING_DUE = "2026-09-07"
_OVERDUE_DUE = "2026-01-01"


def _ok(client: TestClient, token: str, tool: str, **args: object) -> dict[str, Any]:
    response = mcp_call(client, token, tool, args or None)
    assert response.status_code == 200, response.text
    try:
        return mcp_structured(response)
    except AssertionError as exc:
        msg = f"{exc}; parsed={parse_mcp_http(response)}"
        raise AssertionError(msg) from exc


def _has_id(body: dict[str, Any], resource_id: int) -> bool:
    return any(int(item["id"]) == int(resource_id) for item in body.get("items") or [])


def test_todo_crud_complete_history_restore(api_client: TestClient, mcp_token: str) -> None:
    created = _ok(
        api_client,
        mcp_token,
        "todo_create",
        summary="MCP write homework",
        due=_UPCOMING_DUE,
    )
    assert created.get("replayed") is False
    todo_id = created["id"]
    assert todo_id

    got = _ok(api_client, mcp_token, "todo_get", id=str(todo_id))
    assert got["id"] == todo_id
    assert got["summary"] == "MCP write homework"

    history = _ok(api_client, mcp_token, "todo_history", id=str(todo_id))
    versions = history.get("versions") or []
    assert versions
    for row in versions:
        assert row.get("source") == "mcp"
        assert row.get("actor_type") == "agent"

    _ok(
        api_client,
        mcp_token,
        "todo_update",
        id=str(todo_id),
        summary="MCP write homework revised",
    )
    updated = _ok(api_client, mcp_token, "todo_get", id=str(todo_id))
    assert updated["summary"] == "MCP write homework revised"

    _ok(api_client, mcp_token, "todo_complete", id=str(todo_id))
    completed = _ok(api_client, mcp_token, "todo_get", id=str(todo_id))
    assert completed["status"] == "COMPLETED"

    deleted = _ok(api_client, mcp_token, "todo_delete", id=str(todo_id))
    assert deleted.get("deleted") is True
    assert deleted["id"] == todo_id

    restored = _ok(api_client, mcp_token, "todo_restore", id=str(todo_id))
    assert restored["id"] == todo_id
    alive = _ok(api_client, mcp_token, "todo_get", id=str(todo_id))
    assert alive["id"] == todo_id
    assert alive["status"] == "COMPLETED"


def test_todo_search_today_upcoming_overdue(
    api_client: TestClient, mcp_token: str, frozen_clock: FrozenClock
) -> None:
    previous = set_clock(frozen_clock)
    try:
        today = _ok(
            api_client,
            mcp_token,
            "todo_create",
            summary="MCP today chore",
            due="today",
        )
        upcoming = _ok(
            api_client,
            mcp_token,
            "todo_create",
            summary="MCP upcoming chore",
            due=_UPCOMING_DUE,
        )
        overdue = _ok(
            api_client,
            mcp_token,
            "todo_create",
            summary="MCP overdue chore",
            due=_OVERDUE_DUE,
        )

        today_view = _ok(api_client, mcp_token, "todo_search", view="Today")
        assert _has_id(today_view, today["id"])

        upcoming_view = _ok(api_client, mcp_token, "todo_search", view="Upcoming")
        assert _has_id(upcoming_view, upcoming["id"])

        overdue_view = _ok(api_client, mcp_token, "todo_search", view="Overdue")
        assert _has_id(overdue_view, overdue["id"])
    finally:
        set_clock(previous)


def test_todo_create_client_token_does_not_duplicate(
    api_client: TestClient, mcp_token: str
) -> None:
    summary = "MCP idempotent todo"
    first = _ok(
        api_client,
        mcp_token,
        "todo_create",
        summary=summary,
        due=_UPCOMING_DUE,
        client_token="todo-create-once",
    )
    assert first.get("replayed") is False
    second = _ok(
        api_client,
        mcp_token,
        "todo_create",
        summary=summary,
        due=_UPCOMING_DUE,
        client_token="todo-create-once",
    )
    assert second.get("replayed") is True
    assert second["id"] == first["id"]

    found = _ok(api_client, mcp_token, "todo_search", query=summary)
    assert len(found.get("items") or []) == 1
    assert found["items"][0]["id"] == first["id"]
