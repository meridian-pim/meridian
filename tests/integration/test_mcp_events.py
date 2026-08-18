"""MCP event tools：CRUD、搜索、幂等、历史、只读日历与重复范围。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import mcp_call, mcp_structured, parse_mcp_http

pytestmark = pytest.mark.integration

_DTSTART = "2026-09-07T09:00:00+08:00"
_DTEND = "2026-09-07T10:00:00+08:00"
_AGENDA_START = "2026-09-07"
_AGENDA_END = "2026-09-08"
_RECUR_END = "2026-09-13"
_RRULE_DAILY = "FREQ=DAILY;COUNT=5"


def _ok(client: TestClient, token: str, tool: str, **args: object) -> dict[str, Any]:
    response = mcp_call(client, token, tool, args or None)
    assert response.status_code == 200, response.text
    try:
        return mcp_structured(response)
    except AssertionError as exc:
        msg = f"{exc}; parsed={parse_mcp_http(response)}"
        raise AssertionError(msg) from exc


def _tool_error_text(client: TestClient, token: str, tool: str, **args: object) -> str:
    response = mcp_call(client, token, tool, args or None)
    assert response.status_code == 200, response.text
    payload = parse_mcp_http(response)
    result = payload.get("result")
    assert isinstance(result, dict), f"MCP missing result: {payload}"
    assert result.get("isError"), f"expected tool error, got {payload}"
    content = result.get("content") or []
    texts = [item.get("text", "") for item in content if isinstance(item, dict)]
    return " ".join(str(part) for part in texts)


def _items_for(body: dict[str, Any], resource_id: int) -> list[dict[str, Any]]:
    matched = [item for item in body.get("items") or [] if int(item["id"]) == int(resource_id)]
    matched.sort(key=lambda item: str((item.get("instance_start") or {}).get("iso") or ""))
    return matched


def _read_only_calendar(client: TestClient, token: str) -> dict[str, Any]:
    listed = _ok(client, token, "calendar_list")
    calendars = listed.get("calendars") or []
    for row in calendars:
        if not isinstance(row, dict):
            continue
        writable = row.get("writable")
        source = row.get("source_type")
        if writable is False or source in {"external", "generated"}:
            return row
    msg = f"no read-only calendar in {calendars}"
    raise AssertionError(msg)


def test_event_crud_history_delete_restore(api_client: TestClient, mcp_token: str) -> None:
    summary = "MCP homework block"
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary=summary,
        dtstart=_DTSTART,
        dtend=_DTEND,
    )
    assert created.get("replayed") is False
    event_id = created["id"]
    assert event_id

    by_str = _ok(api_client, mcp_token, "event_get", id=str(event_id))
    assert by_str["id"] == event_id
    assert by_str["summary"] == summary

    history = _ok(api_client, mcp_token, "event_history", id=str(event_id))
    versions = history.get("versions") or []
    assert versions
    for row in versions:
        assert row.get("source") == "mcp"
        assert row.get("actor_type") == "agent"

    _ok(
        api_client,
        mcp_token,
        "event_update",
        id=str(event_id),
        summary="MCP homework done",
    )
    after = _ok(api_client, mcp_token, "event_get", id=str(event_id))
    assert after["summary"] == "MCP homework done"

    deleted = _ok(api_client, mcp_token, "event_delete", id=str(event_id))
    assert deleted.get("deleted") is True
    assert deleted["id"] == event_id

    restored = _ok(api_client, mcp_token, "event_restore", id=str(event_id))
    assert restored["id"] == event_id
    alive = _ok(api_client, mcp_token, "event_get", id=str(event_id))
    assert alive["summary"] == "MCP homework done"


def test_event_search_agenda_and_keyword(api_client: TestClient, mcp_token: str) -> None:
    created = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP dentist visit",
        dtstart=_DTSTART,
        dtend=_DTEND,
    )
    event_id = created["id"]

    agenda = _ok(
        api_client,
        mcp_token,
        "event_search",
        start=_AGENDA_START,
        end=_AGENDA_END,
    )
    assert _items_for(agenda, event_id)

    today_event = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP today standup",
        dtstart="today",
    )
    today_agenda = _ok(api_client, mcp_token, "event_search", start="today")
    assert _items_for(today_agenda, today_event["id"])

    keyword = _ok(api_client, mcp_token, "event_search", query="MCP dentist visit")
    hits = _items_for(keyword, event_id)
    assert len(hits) == 1
    assert hits[0].get("summary") == "MCP dentist visit"


def test_event_create_client_token_does_not_duplicate(
    api_client: TestClient, mcp_token: str
) -> None:
    summary = "MCP idempotent dentist"
    first = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary=summary,
        dtstart=_DTSTART,
        dtend=_DTEND,
        client_token="event-create-once",
    )
    assert first.get("replayed") is False
    second = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary=summary,
        dtstart=_DTSTART,
        dtend=_DTEND,
        client_token="event-create-once",
    )
    assert second.get("replayed") is True
    assert second["id"] == first["id"]

    found = _ok(api_client, mcp_token, "event_search", query=summary)
    assert len(found.get("items") or []) == 1
    assert found["items"][0]["id"] == first["id"]


def test_event_create_on_read_only_calendar(api_client: TestClient, mcp_token: str) -> None:
    calendar = _read_only_calendar(api_client, mcp_token)
    text = _tool_error_text(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP write to highlights",
        dtstart=_DTSTART,
        calendar_id=int(calendar["id"]),
    )
    assert "read_only_collection" in text
    lowered = text.casefold()
    assert "writable" in lowered
    assert "local" in lowered


def test_event_recurring_scope_this_future_and_all(api_client: TestClient, mcp_token: str) -> None:
    series = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP daily series",
        dtstart=_DTSTART,
        dtend=_DTEND,
        rrule=_RRULE_DAILY,
    )
    occ = _items_for(
        _ok(
            api_client,
            mcp_token,
            "event_search",
            start=_AGENDA_START,
            end=_RECUR_END,
        ),
        series["id"],
    )
    assert len(occ) >= 2
    recurrence_id = occ[1].get("recurrence_id")
    assert recurrence_id

    _ok(
        api_client,
        mcp_token,
        "event_update",
        id=str(series["id"]),
        summary="MCP just this day",
        scope="this",
        recurrence_id=recurrence_id,
    )
    master = _ok(api_client, mcp_token, "event_get", id=str(series["id"]))
    assert master["summary"] == "MCP daily series"

    future = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP future series",
        dtstart=_DTSTART,
        dtend=_DTEND,
        rrule=_RRULE_DAILY,
    )
    future_occ = _items_for(
        _ok(
            api_client,
            mcp_token,
            "event_search",
            start=_AGENDA_START,
            end=_RECUR_END,
        ),
        future["id"],
    )
    assert len(future_occ) >= 2
    split = _ok(
        api_client,
        mcp_token,
        "event_update",
        id=str(future["id"]),
        summary="MCP from here",
        scope="this_and_future",
        recurrence_id=future_occ[1]["recurrence_id"],
    )
    assert "original" in split
    assert "created" in split
    assert split["created"]["id"] != split["original"]["id"]

    all_ev = _ok(
        api_client,
        mcp_token,
        "event_create",
        summary="MCP all series",
        dtstart=_DTSTART,
        dtend=_DTEND,
        rrule="FREQ=DAILY;COUNT=3",
    )
    _ok(
        api_client,
        mcp_token,
        "event_update",
        id=str(all_ev["id"]),
        summary="MCP all renamed",
        scope="all",
    )
    renamed = _ok(api_client, mcp_token, "event_get", id=str(all_ev["id"]))
    assert renamed["summary"] == "MCP all renamed"
    deleted = _ok(
        api_client,
        mcp_token,
        "event_delete",
        id=str(all_ev["id"]),
        scope="all",
    )
    assert deleted.get("deleted") is True
    assert deleted["id"] == all_ev["id"]
