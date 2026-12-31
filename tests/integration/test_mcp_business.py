"""通过个人凭证和真实 MCP transport 验证新业务权限，不为旧令牌扩权。"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.clock import FrozenClock, set_clock
from meridian.core.config import Settings
from meridian.db.models.audit import AuditLog
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.time_record import TimeRecord
from meridian.db.models.user import User
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.mcp_tokens.access import LEGACY
from meridian.domain.time_records.service import TimeRecordService
from meridian.mcp.context import get_session_factory
from tests.integration.conftest import login, mcp_call, mcp_structured
from tests.integration.test_api_tags_history import _run_tag_operation
from tests.integration.test_mcp_auth import _prime_mcp
from tests.integration.test_mcp_scopes import EVENT, TOKENS, _denied, _names

pytestmark = pytest.mark.integration
BUSINESS = [
    "time.read",
    "time.write",
    "projects.read",
    "projects.write",
    "tags.read",
    "tags.write",
    "trash.read",
    "search.read",
]
FULL = [*LEGACY, *BUSINESS]


def _issue(client: TestClient, headers: dict[str, str], scopes: list[str]) -> str:
    response = client.post(TOKENS, headers=headers, json={"label": "business", "scopes": scopes})
    assert response.status_code < 300
    return str(response.json()["token"])


def _ok(client: TestClient, token: str, tool: str, **kwargs: Any) -> dict[str, Any]:
    return mcp_structured(mcp_call(client, token, tool, kwargs))


def test_hierarchy_and_ownership(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    mcp_token: str,
) -> None:
    c = api_client
    token = _issue(c, login(c, api_account), FULL)
    other = _issue(c, login(c, other_api_account), FULL)
    assert "project_tree" not in _names(c, mcp_token)
    _denied(c, mcp_token, "project_tree")
    _denied(c, mcp_token, "todo_create", summary="ignored", project_id="2")
    tree = _ok(c, token, "project_tree")
    root = None
    for depth in range(13):
        tree = _ok(
            c,
            token,
            "project_save",
            kind="folder",
            name=str(depth),
            node_id=None,
            folder_id=root,
            revision=tree["revision"],
        )
        root = tree["folders"][-1]["id"]
    _denied(
        c,
        token,
        "project_save",
        kind="folder",
        name="cycle",
        node_id=tree["folders"][0]["id"],
        folder_id=root,
        revision=tree["revision"],
    )
    args = {
        "kind": "project",
        "name": "work",
        "node_id": None,
        "folder_id": root,
        "revision": tree["revision"],
    }
    saved = _ok(c, token, "project_save", **args)
    pid = saved["projects"][0]["id"]
    assert isinstance(pid, str)
    _denied(c, token, "project_save", **{**args, "name": "stale"})
    assert _ok(c, other, "project_tree")["folders"] == []
    assert _ok(c, token, "todo_tree")["items"] == []
    for prefix, list_tool, payload in (
        ("event", "event_projects", EVENT),
        ("todo", "todo_tree", {"summary": "root"}),
    ):
        rid = str(_ok(c, token, prefix + "_create", **payload)["id"])
        before = _ok(c, token, list_tool, resource_id=rid)["items"][0]
        binding = {
            "resource_id": rid,
            "project_id": pid,
            "project_revision": before["project_revision"],
        }
        _denied(c, other, prefix + "_bind_project", **binding)
        after = _ok(c, token, prefix + "_bind_project", **binding)["items"][0]
        assert after["project_id"] == pid and after["revision"] == before["revision"]
        _denied(c, token, prefix + "_bind_project", **binding)
        assert _ok(c, token, list_tool, project_id=pid)["items"] == [after]
        assert _ok(c, other, list_tool, project_id=pid)["items"] == []
        old = _ok(c, mcp_token, prefix + "_get", id=rid)
        assert "project" not in str(old) and "parent_id" not in str(old)
    parent = _ok(c, token, "todo_tree")["items"][0]
    link = {"parent_id": parent["id"], "parent_revision": parent["revision"]}
    child = _ok(c, token, "subtask_create", summary="child", client_token="once", **link)["items"][
        0
    ]
    _denied(c, token, "subtask_create", summary="child", client_token="once", **link)
    assert _ok(c, token, "todo_tree", parent_id=parent["id"])["items"] == [child]
    _denied(
        c,
        token,
        "subtask_set",
        resource_id=parent["id"],
        revision=parent["revision"],
        expected_parent_id=None,
        parent_id=child["id"],
        parent_revision=child["revision"],
    )
    child_ref = {"resource_id": child["id"], "revision": child["revision"]}
    _ok(c, token, "subtask_set", expected_parent_id=parent["id"], parent_id=None, **child_ref)
    _denied(c, token, "subtask_set", expected_parent_id=parent["id"], parent_id=None, **child_ref)
    assert _ok(c, token, "subtask_set", expected_parent_id=None, **link, **child_ref)["items"] == [
        child
    ]

    _ok(c, token, "todo_delete", id=parent["id"])
    visible = _ok(c, token, "todo_tree", resource_id=child["id"])["items"][0]
    assert visible["parent_id"] is None
    _ok(c, token, "subtask_set", expected_parent_id=None, parent_id=None, **child_ref)
    _ok(c, token, "todo_restore", id=parent["id"])
    assert not _ok(c, token, "todo_tree", parent_id=parent["id"])["items"]


def test_time_and_search(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    mcp_token: str,
) -> None:
    c = api_client
    headers = login(c, api_account)
    token = _issue(c, headers, FULL)
    limited = _issue(c, headers, ["time.read"])
    search = _issue(c, headers, [*LEGACY, "search.read"])
    other = _issue(c, login(c, other_api_account), FULL)
    args = {
        "description": "midnight #work",
        "started_at": "2025-01-01T23:30",
        "ended_at": "2025-01-02T00:30",
    }
    _denied(c, limited, "time_add", client_token="once", **args)
    added = _ok(c, token, "time_add", client_token="once", **args)["record"]
    _denied(c, token, "time_add", client_token="once", **args)
    assert _ok(c, limited, "time_summary", start="2025-01-02")["total_seconds"] == 1800
    assert _ok(c, limited, "time_summary", start="2025-01-01")["total_seconds"] == 1800
    _ok(
        c,
        token,
        "time_add",
        client_token="second",
        description="midnight",
        started_at="2025-01-02T02:00",
        ended_at="2025-01-02T03:00",
    )
    first = _ok(c, limited, "time_list", start="2025-01-02", limit=1)
    second = _ok(c, limited, "time_list", start="2025-01-02", limit=1, cursor=first["next_cursor"])
    assert second["next_cursor"] is None and second["items"][0]["id"] == added["id"]
    assert "project" not in str(second) and "linked" not in str(second)
    _denied(c, limited, "time_list", start="2025-01-02", project_id="1")
    assert _ok(c, other, "time_list", start="2025-01-02")["items"] == []
    assert _ok(c, mcp_token, "search", query="midnight")["items"] == []
    _denied(c, mcp_token, "search_extended", query="midnight")
    _denied(c, search, "search_extended", query="midnight", kinds=["time_record"])
    hidden = _ok(c, search, "search_extended", query="midnight", limit=1)
    assert not hidden["items"] and not hidden["next_cursor"] and "time_record" not in str(hidden)
    hit = _ok(c, token, "search_extended", query="midnight", limit=1)
    assert hit["items"][0]["kind"] == "time_record" and hit["next_cursor"]
    _denied(c, search, "search_extended", query="midnight", cursor=hit["next_cursor"])
    assert (
        len(_ok(c, token, "search_extended", query="midnight", cursor=hit["next_cursor"])["items"])
        == 1
    )
    clock = FrozenClock(datetime(2025, 1, 2, 15, 59, tzinfo=UTC))
    previous = set_clock(clock)
    try:
        first_hit = _ok(c, token, "search_extended", query="midnight", limit=1, start="today")
        clock.advance(timedelta(minutes=5))
        next_hit = _ok(
            c,
            token,
            "search_extended",
            query="midnight",
            limit=1,
            start="today",
            cursor=first_hit["next_cursor"],
        )
        assert first_hit["as_of"] == next_hit["as_of"] and first_hit["start"] == next_hit["start"]
        assert first_hit["items"][0]["id"] != next_hit["items"][0]["id"]
        assert next_hit["next_cursor"] is None
    finally:
        set_clock(previous)
    edit = {
        **args,
        "record_id": added["id"],
        "timer_version": added["timer_version"],
        "description": "edited",
    }
    _denied(c, other, "time_edit", **edit)
    _ok(c, token, "time_edit", **edit)
    _denied(c, token, "time_edit", **edit)
    assert _ok(c, token, "time_list", start="2025-01-01")["items"][0]["description"] == "edited"


def test_parallel_timers(api_client: TestClient, api_account: tuple[str, str]) -> None:
    c = api_client
    t = _issue(c, login(c, api_account), ["time.read", "time.write"])
    one = _ok(c, t, "timer_start", client_token="a", description="A")["record"]
    two = _ok(c, t, "timer_start", client_token="b", description="B")["record"]
    _denied(c, t, "timer_start", client_token="c", description="A")
    _denied(c, t, "timer_start", client_token="a", description="different")
    for action in ("pause", "resume", "finish"):
        args = {"record_id": one["id"], "timer_version": one["timer_version"]}
        _denied(c, t, "timer_action", action="switch", **args)
        one = _ok(c, t, "timer_action", action=action, **args)["record"]
        _denied(c, t, "timer_action", action=action, **args)
        if action == "resume":
            assert one["id"] != args["record_id"]
    assert _ok(c, t, "timer_status")["items"] == [two]
    _prime_mcp(write_enabled=False)
    assert "timer_start" not in _names(c, t)
    _denied(
        c,
        t,
        "timer_action",
        action="finish",
        record_id=two["id"],
        timer_version=two["timer_version"],
    )
    assert _ok(c, t, "timer_status")["items"] == [two]


def test_tags_and_trash(
    integration_settings: Settings,
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    c = api_client
    headers = login(c, api_account)
    t = _issue(c, headers, FULL)
    read = _issue(c, headers, ["events.read", "tasks.read", "contacts.read", "trash.read"])
    ids = [
        str(_ok(c, t, "todo_create", summary=f"test {i}", categories=["Work", "Other"])["id"])
        for i in range(2)
    ]
    tags = _ok(c, t, "tag_catalog")
    color = _ok(c, t, "tag_color", name="work", color="#aabbcc", revision=tags["revision"])
    _denied(c, t, "tag_color", name="work", color=None, revision=tags["revision"])
    order = _ok(c, t, "tag_order", names=["other", "work"], revision=color["revision"])
    assert order["items"][1]["color"] == "#aabbcc"
    _denied(c, t, "tag_rename", name="work", new_name="Other", revision=order["revision"])
    changed = _ok(c, t, "tag_rename", name="work", new_name="Focus", revision=order["revision"])
    assert changed["processed"] == 2
    display = _ok(c, t, "tag_rename", name="focus", new_name="FOCUS", revision=changed["revision"])
    assert display["processed"] == 2
    assert display["items"][1] == {**changed["items"][1], "display_name": "FOCUS"}
    for rid in ids:
        assert "focus" in str(_ok(c, t, "todo_get", id=rid))
    pending = c.patch("/api/v1/tags/focus", headers=headers, json={"name": "later"}).json()
    operation = str(pending["id"])
    progress = _ok(c, t, "tag_operation", operation_id=operation)
    assert progress["state"] == "pending" and "error" not in progress
    other = _issue(c, login(c, other_api_account), FULL)
    _denied(c, other, "tag_operation", operation_id=operation)
    asyncio.run(_run_tag_operation(integration_settings, int(operation)))
    assert _ok(c, t, "tag_operation", operation_id=operation)["state"] == "done"
    for rid in ids:
        _ok(c, t, "todo_delete", id=rid)
    first = _ok(c, read, "trash_list", start="today", limit=1)
    assert first["items"][0]["restore_tool"] is None
    last = _ok(c, t, "trash_list", start="today", limit=1, cursor=first["next_cursor"])
    item = last["items"][0]
    assert item["restore_tool"] == "todo_restore" and item["id"] == ids[0]
    assert last["next_cursor"] is None
    assert not _ok(c, other, "trash_list", start="today")["items"]
    _ok(c, t, item["restore_tool"], id=item["id"])
    assert len(_ok(c, t, "trash_list", start="today")["items"]) == 1


def test_plugin_search_consent(api_client: TestClient, api_account: tuple[str, str]) -> None:
    c = api_client
    headers = login(c, api_account)
    key = "plugin_example_ping"
    scope = c.get("/api/v1/me/mcp-permissions").json()["search:" + key]
    t = _issue(c, headers, [*FULL, scope])
    limited = _issue(c, headers, FULL)
    _denied(c, limited, "search_extended", query=key, kinds=[key])
    assert "plugin_hits" not in _ok(c, limited, "search_extended", query=key)
    assert _ok(c, t, "search_extended", query=key)["plugin_hits"] == [
        {"kind": key, "id": "ping", "title": "Example ping"}
    ]
    for enabled in (False, True):
        response = c.patch(
            "/api/v1/plugins/example/enabled", headers=headers, json={"enabled": enabled}
        )
        assert response.status_code == 200
        assert "plugin_hits" not in _ok(c, t, "search_extended", query=key)
        _denied(c, t, "search_extended", query=key, kinds=[key])


async def test_time_projection_and_bigint(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    """空描述不能回落到历史标题，连命中数和游标也不能透露。"""
    engine = create_engine(integration_settings)
    rid = 2**60 + (uuid4().int % (2**52)) * 2 + 1
    try:
        async with session_scope(create_session_factory(engine)) as session:
            uid = await session.scalar(select(User.id).where(User.username == api_account[0]))
            session.add(
                TimeRecord(
                    user_id=uid,
                    id=rid,
                    started_at=datetime(2025, 3, 1, 8, tzinfo=UTC),
                    ended_at=datetime(2025, 3, 1, 9, tzinfo=UTC),
                    description="",
                    linked_summary="private-snapshot",
                )
            )
    finally:
        await engine.dispose()
    c = api_client
    t = _issue(c, login(c, api_account), FULL)
    _denied(
        c,
        t,
        "timer_start",
        description="private-input",
        client_token="unused",
        unknown="private-input",
    )
    audit_engine = create_engine(integration_settings)
    try:
        async with session_scope(create_session_factory(audit_engine)) as session:
            detail = await session.scalar(
                select(AuditLog.detail).where(
                    AuditLog.user_id == uid, AuditLog.action == "mcp.timer_start"
                )
            )
            assert detail == {"ok": False, "reason": "invalid_payload"}
    finally:
        await audit_engine.dispose()
    page = _ok(c, t, "time_list", start="2025-03-01")
    assert page["items"][0]["id"] == str(rid) and "private-snapshot" not in str(page)
    hits = _ok(c, t, "search_extended", query="private-snapshot", limit=1)
    assert not hits["items"] and hits["next_cursor"] is None
    _denied(c, t, "timer_action", record_id=str(2**63), timer_version="1", action="finish")
    _denied(c, t, "timer_action", record_id=rid, timer_version="1", action="finish")


def test_time_revoke_reopen_rolls_back(
    api_client: TestClient, api_account: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """写已 flush 后撤权再打开，连一次性请求号都不能提交。"""
    c = api_client
    headers = login(c, api_account)
    row = c.post(
        TOKENS, headers=headers, json={"label": "race", "scopes": ["time.read", "time.write"]}
    ).json()
    create = TimeRecordService.create
    invoked = False

    async def interrupt(*args: Any, **kwargs: Any) -> Any:
        nonlocal invoked
        result = await create(*args, **kwargs)
        async with get_session_factory()() as separate:
            token = await separate.get(McpToken, row["id"])
            for scopes in [[], row["scopes"]]:
                token.scopes = scopes
                token.scope_version += 1
                await separate.commit()
        invoked = True
        return result

    t = row["token"]
    payload = {
        "description": "race",
        "client_token": "retry",
        "started_at": "2025-01-01T10:00",
        "ended_at": "2025-01-01T11:00",
    }
    with monkeypatch.context() as patch:
        patch.setattr(TimeRecordService, "create", interrupt)
        _denied(c, t, "time_add", **payload)
    assert invoked and not _ok(c, t, "time_list", start="2025-01-01")["items"]
    assert _ok(c, t, "time_add", **payload)["record"]["description"] == "race"
