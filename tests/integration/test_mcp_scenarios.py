"""MCP 自然语言场景：用工具端到端模拟 7 个 Agent 请求。"""

from __future__ import annotations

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


def _rid(body: dict[str, Any]) -> str:
    return str(body["id"])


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


def _birthday(detail: dict[str, Any]) -> dict[str, Any]:
    dates = detail.get("dates")
    assert isinstance(dates, list), detail
    found = next((item for item in dates if item.get("kind") == "birthday"), None)
    assert found is not None, detail
    assert isinstance(found, dict)
    return found


def test_today_agenda_what_is_scheduled(api_client: TestClient, mcp_token: str) -> None:
    """今天有什么安排。"""
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        {"summary": "晨会", "dtstart": _local_iso(hour=11)},
    )
    found = _ok(api_client, mcp_token, "event_search", {"start": "today"})
    assert _has_id(found["items"], created["id"])


def test_next_week_exams_keyword_not_limited_to_today(
    api_client: TestClient, mcp_token: str
) -> None:
    """下周有哪些考试。关键词搜索不限今天。"""
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        {"summary": "期末考试", "dtstart": _local_iso(days=7, hour=9)},
    )
    found = _ok(api_client, mcp_token, "event_search", {"query": "考试"})
    assert _has_id(found["items"], created["id"])


def test_find_all_amc_todos(api_client: TestClient, mcp_token: str) -> None:
    """找一下所有 #AMC 的待办。"""
    created = _ok(
        api_client,
        mcp_token,
        "todo_create",
        {"summary": "刷题", "categories": ["AMC"]},
    )
    assert normalize_tag_name("AMC") in list(created.get("tags") or [])

    todos = _ok(
        api_client,
        mcp_token,
        "todo_search",
        {"query": "刷题", "tags_any": ["AMC"]},
    )
    assert _has_id(todos["items"], created["id"])

    unified = _ok(
        api_client,
        mcp_token,
        "search",
        {"kinds": ["task"], "tags_any": ["AMC"]},
    )
    assert _has_id(unified["items"], created["id"]) or _has_id(unified["tasks"], created["id"])

    listed = _ok(api_client, mcp_token, "tag_list")
    names = {item["name"] for item in listed["tags"]}
    assert normalize_tag_name("AMC") in names


def test_zhang_san_birthday(api_client: TestClient, mcp_token: str) -> None:
    """张三生日是什么时候。"""
    created = _ok(
        api_client,
        mcp_token,
        "contact_create",
        {"fn": "张三", "birthday": "1990-05-01"},
    )
    hits = _ok(api_client, mcp_token, "contact_search", {"query": "张三"})
    assert _has_id(hits["items"], created["id"])

    detail = _ok(
        api_client,
        mcp_token,
        "contact_get",
        {"id": _rid(created), "detail": True},
    )
    birthday = _birthday(detail)
    assert birthday["month"] == 5
    assert birthday["day"] == 1


def test_dentist_appointment_tomorrow_15(api_client: TestClient, mcp_token: str) -> None:
    """帮我明天下午三点加一个牙医预约。"""
    dtstart = _local_iso(days=1, hour=15)
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        {"summary": "牙医预约", "dtstart": dtstart},
    )
    got = _ok(api_client, mcp_token, "event_get", {"id": _rid(created)})
    assert got["summary"] == "牙医预约"
    iso = (got.get("dtstart") or {}).get("iso")
    assert isinstance(iso, str)
    assert "T15:00:00" in iso


def test_complete_organize_notes_todo(api_client: TestClient, mcp_token: str) -> None:
    """把「整理笔记」这个待办标记完成。"""
    created = _ok(api_client, mcp_token, "todo_create", {"summary": "整理笔记"})
    _ok(api_client, mcp_token, "todo_complete", {"id": _rid(created)})
    got = _ok(api_client, mcp_token, "todo_get", {"id": _rid(created)})
    assert got["status"] == "COMPLETED"


def test_event_history_what_changed_yesterday(api_client: TestClient, mcp_token: str) -> None:
    """这个事件我昨天改过什么。"""
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        {"summary": "评审", "dtstart": _local_iso(hour=16)},
    )
    event_id = _rid(created)
    _ok(
        api_client,
        mcp_token,
        "event_update",
        {"id": event_id, "summary": "评审（改）"},
    )
    history = _ok(api_client, mcp_token, "event_history", {"id": event_id})
    versions = history["versions"]
    assert {row["change_type"] for row in versions} >= {"create", "update"}
    for row in versions:
        assert row["source"] == "mcp"
        assert row["actor_type"] == "agent"
