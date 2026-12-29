"""MCP overlay_* 与主工具按令牌视图合成。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.core.ids import new_href
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.external import ExternalSource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ActorType, ChangeSource, CollectionType, SourceType
from meridian.domain.app_settings import service as settings_service
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.domain.collections.service import CollectionService
from meridian.domain.mcp_tokens.service import McpTokenService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from tests.integration.conftest import (
    login,
    mcp_call,
    mcp_envelope,
    mcp_headers,
    mcp_structured,
    parse_mcp_http,
)

pytestmark = pytest.mark.integration

_WINDOW = {"start": "2026-09-07", "end": "2026-09-08"}
_OVERLAY_TOOLS = {
    "overlay_status",
    "overlay_search_original",
    "overlay_upsert",
    "overlay_clear",
}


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


def _tool_names(client: TestClient, token: str) -> set[str]:
    response = client.post(
        "/mcp",
        headers=mcp_headers(token, "tools/list"),
        json=mcp_envelope("tools/list"),
    )
    assert response.status_code == 200, response.text
    payload = parse_mcp_http(response)
    tools = payload.get("result", {}).get("tools") or []
    names: set[str] = set()
    for item in tools:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if isinstance(name, str):
            names.add(name)
    return names


def _prime_mcp(**changes: Any) -> None:
    runtime = RuntimeSettings.defaults()
    prime_snapshot_cache(replace(runtime, mcp=replace(runtime.mcp, **changes)))


async def _seed_external_event(settings: Settings, user_id: int) -> tuple[int, int, str]:
    runtime = RuntimeSettings.defaults()
    uid = f"overlay-mcp-{uuid4().hex}@meridian.test"
    raw = (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
        f"UID:{uid}\nDTSTART;VALUE=DATE:20260907\n"
        "DTEND;VALUE=DATE:20260908\nSUMMARY:Overlay school mcp\n"
        "END:VEVENT\nEND:VCALENDAR\n"
    ).encode()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            ext = await CollectionService().create_with_slug(
                session,
                user_id=user_id,
                collection_type=CollectionType.CALENDAR,
                slug=f"ext-mcp-{uuid4().hex[:12]}",
                name="School mcp overlay",
                supported_components=["VEVENT", "VTODO"],
                source_type=SourceType.EXTERNAL,
                runtime=runtime,
            )
            source = ExternalSource(
                user_id=user_id,
                name=f"school-mcp-{uuid4().hex[:8]}",
                kind="caldav",
                base_url="https://cal.example.test/mcp-overlay/",
            )
            session.add(source)
            await session.flush()
            event = await ResourceService(runtime).put(
                session,
                collection_id=ext.id,
                href=new_href(),
                raw_data=raw,
                external_source_id=source.id,
                external_href="/remote/school-mcp.ics",
                meta=WriteMeta(
                    actor_type=ActorType.EXTERNAL,
                    actor_id=source.id,
                    source=ChangeSource.SYNC,
                ),
            )
            return int(ext.id), int(event.resource_id), uid
    finally:
        await engine.dispose()


async def _issue_original_token(settings: Settings, username: str) -> str:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await McpTokenService().issue(
                session, username=username, label="original-mcp", show_original=True
            )
            return issued.token
    finally:
        await engine.dispose()


def test_overlay_view_lists_overlay_tools(api_client: TestClient, mcp_token: str) -> None:
    names = _tool_names(api_client, mcp_token)
    assert names >= _OVERLAY_TOOLS


async def test_original_view_hides_overlay_tools(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    token = await _issue_original_token(integration_settings, api_account[0])
    names = _tool_names(api_client, token)
    assert names.isdisjoint(_OVERLAY_TOOLS)
    listed = mcp_call(api_client, token, "calendar_list")
    assert listed.status_code == 200, listed.text


def test_overlay_tools_disabled_hides_tools(api_client: TestClient, mcp_token: str) -> None:
    _prime_mcp(overlay_tools_enabled=False)
    names = _tool_names(api_client, mcp_token)
    assert names.isdisjoint(_OVERLAY_TOOLS)
    response = mcp_call(api_client, mcp_token, "overlay_status", {"id": "1"})
    assert response.status_code == 200, response.text
    assert "Unknown tool: overlay_status" in _tool_error_text(
        api_client, mcp_token, "overlay_status", id="1"
    )


@pytest.fixture
async def mcp_write_disabled(integration_settings: Settings) -> AsyncIterator[None]:
    """持久化禁写配置，让独立 MCP 请求在快照失效后仍读到同一约束。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    key = "mcp.write_enabled"
    try:
        async with session_scope(factory) as session:
            row = await session.get(AppSetting, key)
            previous = row.value if row else None
            if row is None:
                session.add(AppSetting(key=key, value=False))
            else:
                row.value = False
        settings_service.invalidate_snapshot_cache()
        try:
            yield
        finally:
            async with session_scope(factory) as session:
                row = await session.get(AppSetting, key)
                assert row is not None
                if previous is None:
                    await session.delete(row)
                else:
                    row.value = previous
    finally:
        settings_service.invalidate_snapshot_cache()
        await engine.dispose()


@pytest.mark.usefixtures("mcp_write_disabled")
async def test_write_disabled_rejects_overlay_mutate(
    api_client: TestClient,
    mcp_token: str,
    api_account: tuple[str, str],
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """禁写在到期重读前后都优先于资源操作，不创建或清除覆盖。"""
    login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    _, event_id, _ = await _seed_external_event(integration_settings, user_id)
    target = str(event_id)

    # 只推进设置模块的单调时钟，保留真实请求、鉴权和缓存过期逻辑。
    tick = 0.0
    monkeypatch.setattr(settings_service, "time", SimpleNamespace(monotonic=lambda: tick))
    settings_service.invalidate_snapshot_cache()
    assert _ok(api_client, mcp_token, "overlay_status", id=target)["items"] == []
    initial = settings_service.cached_snapshot()
    assert not initial.mcp.write_enabled
    text = _tool_error_text(
        api_client,
        mcp_token,
        "overlay_upsert",
        kind="patch",
        id=target,
        summary="nope",
    )
    assert "mcp_write_disabled" in text
    tick += settings_service.SNAPSHOT_TTL_SECONDS
    clear_text = _tool_error_text(api_client, mcp_token, "overlay_clear", id=target)
    assert "mcp_write_disabled" in clear_text
    refreshed = settings_service.cached_snapshot()
    assert refreshed is not initial
    assert not refreshed.mcp.write_enabled
    tick += settings_service.SNAPSHOT_TTL_SECONDS + 1
    assert "mcp_write_disabled" in _tool_error_text(
        api_client, mcp_token, "overlay_upsert", kind="patch", id=target, summary="nope"
    )
    assert _ok(api_client, mcp_token, "overlay_status", id=target)["items"] == []


async def test_original_token_unknown_tool_not_http_404(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    token = await _issue_original_token(integration_settings, api_account[0])
    response = mcp_call(api_client, token, "overlay_status", {"id": "1"})
    assert response.status_code == 200, response.text
    assert response.status_code != 404
    assert "Unknown tool: overlay_status" in _tool_error_text(
        api_client, token, "overlay_status", id="1"
    )


async def test_original_search_differs_after_overlay_patch(
    api_client: TestClient,
    mcp_token: str,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    login(api_client, api_account)
    user_id = int(api_client.get("/api/v1/auth/me").json()["user"]["id"])
    _collection_id, event_id, _uid = await _seed_external_event(integration_settings, user_id)
    original_token = await _issue_original_token(integration_settings, api_account[0])

    _ok(
        api_client,
        mcp_token,
        "overlay_upsert",
        kind="patch",
        id=str(event_id),
        summary="Patched school mcp",
    )
    overlay_items = _ok(api_client, mcp_token, "event_search", **_WINDOW).get("items") or []
    original_items = _ok(api_client, original_token, "event_search", **_WINDOW).get("items") or []
    overlay_hit = next(item for item in overlay_items if int(item["id"]) == event_id)
    original_hit = next(item for item in original_items if int(item["id"]) == event_id)
    assert overlay_hit.get("overlay") == "patch"
    assert "overlay" not in original_hit
    peek = _ok(api_client, mcp_token, "overlay_search_original", **_WINDOW)
    peek_hit = next(item for item in (peek.get("items") or []) if int(item["id"]) == event_id)
    assert "overlay" not in peek_hit


async def test_original_token_readonly_write_still_fails(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    token = await _issue_original_token(integration_settings, api_account[0])
    listed = _ok(api_client, token, "calendar_list")
    readonly = next(
        row
        for row in listed.get("calendars") or []
        if row.get("source_type") in {"external", "generated"}
    )
    assert readonly.get("writable") is False
    text = _tool_error_text(
        api_client,
        token,
        "event_create",
        summary="Original token overlay",
        dtstart="2026-09-07T09:00:00+08:00",
        calendar_id=int(readonly["id"]),
    )
    assert "read_only_collection" in text
    assert "原文" in text or "local" in text.casefold()
