"""MCP 联系人：创建、搜索、详情、更新、历史、删除恢复与幂等。"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import mcp_call, mcp_structured, parse_mcp_http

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


def _expect_tool_error(
    client: TestClient,
    token: str,
    tool: str,
    args: dict[str, object],
) -> None:
    response = mcp_call(client, token, tool, args)
    if response.status_code != 200:
        return
    payload = parse_mcp_http(response)
    if "error" in payload:
        return
    result = payload.get("result")
    assert isinstance(result, dict) and result.get("isError"), payload


def test_contact_create_search_get_update_history_restore(
    api_client: TestClient, mcp_token: str
) -> None:
    created = _ok(
        api_client,
        mcp_token,
        "contact_create",
        {
            "fn": "Ada",
            "emails": ["ada@example.test"],
            "birthday": "1990-05-01",
        },
    )
    contact_id = _rid(created)
    assert created.get("replayed") is False

    hits = _ok(api_client, mcp_token, "contact_search", {"query": "Ada"})
    assert _has_id(hits["items"], contact_id)

    detail = _ok(
        api_client,
        mcp_token,
        "contact_get",
        {"id": contact_id, "detail": True},
    )
    assert detail["fn"] == "Ada"
    assert "ada@example.test" in detail["emails"]

    updated = _ok(
        api_client,
        mcp_token,
        "contact_update",
        {"id": contact_id, "organization": "Analytical Engine"},
    )
    assert int(updated["id"]) == int(contact_id)

    shown = _ok(api_client, mcp_token, "contact_get", {"id": contact_id})
    assert shown["organization"] == "Analytical Engine"

    history = _ok(api_client, mcp_token, "contact_history", {"id": contact_id})
    items = history["items"]
    assert isinstance(items, list)
    assert {row["change_type"] for row in items} >= {"create", "update"}
    for row in items:
        assert row["source"] == "mcp"
        assert row["actor_type"] == "agent"

    deleted = _ok(api_client, mcp_token, "contact_delete", {"id": contact_id})
    assert deleted.get("deleted") is True
    _expect_tool_error(api_client, mcp_token, "contact_get", {"id": contact_id})

    restored = _ok(api_client, mcp_token, "contact_restore", {"id": contact_id})
    assert int(restored["id"]) == int(contact_id)
    after = _ok(api_client, mcp_token, "contact_get", {"id": contact_id})
    assert after["fn"] == "Ada"
    assert after["organization"] == "Analytical Engine"


def test_contact_create_client_token_idempotent(api_client: TestClient, mcp_token: str) -> None:
    client_token = uuid.uuid4().hex
    args: dict[str, object] = {
        "fn": "Ada",
        "emails": ["ada@example.test"],
        "client_token": client_token,
    }
    first = _ok(api_client, mcp_token, "contact_create", args)
    second = _ok(api_client, mcp_token, "contact_create", args)
    assert first.get("replayed") is False
    assert second.get("replayed") is True
    assert int(first["id"]) == int(second["id"])


@pytest.mark.parametrize(
    ("raw", "year"),
    [("1990-05-01", 1990), ("--05-01", None)],
)
def test_contact_birthday_parsed_on_detail_get(
    api_client: TestClient, mcp_token: str, raw: str, year: int | None
) -> None:
    created = _ok(
        api_client,
        mcp_token,
        "contact_create",
        {"fn": "Ada", "emails": ["ada@example.test"], "birthday": raw},
    )
    detail = _ok(
        api_client,
        mcp_token,
        "contact_get",
        {"id": _rid(created), "detail": True},
    )
    assert "ada@example.test" in detail["emails"]
    birthday = _birthday(detail)
    assert birthday["month"] == 5
    assert birthday["day"] == 1
    assert birthday["year"] == year
