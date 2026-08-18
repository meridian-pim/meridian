"""MCP search / highlights / tag_list。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import get_clock
from meridian.domain.tags.schemas import normalize_tag_name
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import mcp_call, mcp_structured

pytestmark = pytest.mark.integration


def _ok(
    client: TestClient,
    token: str,
    tool: str,
    args: dict[str, object] | None = None,
) -> dict[str, Any]:
    response = mcp_call(client, token, tool, args)
    assert response.status_code == 200, response.text
    return mcp_structured(response)


def _local_iso(*, days: int = 0, hour: int = 9, minute: int = 0) -> str:
    day = get_clock().today_in(TEST_USER_TZID) + timedelta(days=days)
    when = datetime(
        day.year,
        day.month,
        day.day,
        hour,
        minute,
        tzinfo=ZoneInfo(TEST_USER_TZID),
    )
    return when.isoformat()


def _has_id(items: list[Any], resource_id: int | str) -> bool:
    want = int(resource_id)
    return any(isinstance(item, dict) and int(item["id"]) == want for item in items)


def test_tag_list_includes_event_category(api_client: TestClient, mcp_token: str) -> None:
    tag = f"exam-{uuid.uuid4().hex[:8]}"
    _ok(
        api_client,
        mcp_token,
        "event_create",
        {
            "summary": "分类标签事件",
            "dtstart": _local_iso(),
            "categories": [tag],
        },
    )
    listed = _ok(api_client, mcp_token, "tag_list")
    tags = listed["tags"]
    assert isinstance(tags, list)
    expected = normalize_tag_name(tag)
    row = next((item for item in tags if item.get("name") == expected), None)
    assert row is not None, tags
    assert row["event_count"] >= 1


def test_search_query_across_event_task_contact(api_client: TestClient, mcp_token: str) -> None:
    needle = f"qx{uuid.uuid4().hex[:8]}"
    event = _ok(
        api_client,
        mcp_token,
        "event_create",
        {"summary": f"{needle} meetup", "dtstart": _local_iso()},
    )
    todo = _ok(
        api_client,
        mcp_token,
        "todo_create",
        {"summary": f"{needle} chore"},
    )
    contact = _ok(
        api_client,
        mcp_token,
        "contact_create",
        {"fn": f"{needle} Person"},
    )

    result = _ok(api_client, mcp_token, "search", {"query": needle})
    kinds = {item["kind"] for item in result["items"]}
    assert kinds >= {"event", "task", "contact"}
    assert _has_id(result["items"], event["id"])
    assert _has_id(result["items"], todo["id"])
    assert _has_id(result["items"], contact["id"])
    assert _has_id(result["events"], event["id"])
    assert _has_id(result["tasks"], todo["id"])
    assert _has_id(result["contacts"], contact["id"])


def test_highlights_returns_items_list(api_client: TestClient, mcp_token: str) -> None:
    _ok(
        api_client,
        mcp_token,
        "contact_create",
        {"fn": "Ada", "birthday": "1990-05-01"},
    )
    body = _ok(api_client, mcp_token, "highlights")
    assert isinstance(body["items"], list)
