"""MCP 鉴权与守卫：401 / 吊销 / last_used_at / 开关 / 限流 / 条数钳制。"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.models.mcp_token import McpToken
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.domain.mcp_tokens.schemas import parse_mcp_token
from meridian.domain.mcp_tokens.service import McpTokenService, reset_mcp_token_cache
from meridian.mcp.auth import reset_mcp_limiter
from tests.integration.conftest import (
    mcp_call,
    mcp_envelope,
    mcp_headers,
    mcp_structured,
    parse_mcp_http,
)

pytestmark = pytest.mark.integration

_EVENT_CREATE: dict[str, object] = {
    "summary": "Auth fixture",
    "dtstart": "2026-09-07T09:00:00+08:00",
    "time_type": "zoned",
    "tzid": "Asia/Shanghai",
}
_EVENT_WINDOW: dict[str, object] = {"start": "2026-09-07", "end": "2026-09-08"}


def _error_code(response: Any) -> str:
    payload = response.json()
    code = payload.get("error", {}).get("code")
    assert isinstance(code, str), payload
    return code


def _tool_error_text(response: Any) -> str:
    payload = parse_mcp_http(response)
    if "error" in payload:
        return str(payload["error"])
    result = payload.get("result")
    if isinstance(result, dict) and result.get("isError"):
        content = result.get("content") or []
        texts = [item.get("text", "") for item in content if isinstance(item, dict)]
        return " ".join(str(text) for text in texts)
    msg = f"expected MCP tool error: {payload}"
    raise AssertionError(msg)


def _prime_mcp(**changes: Any) -> None:
    runtime = RuntimeSettings.defaults()
    prime_snapshot_cache(replace(runtime, mcp=replace(runtime.mcp, **changes)))


def _token_id(token: str) -> int:
    parsed = parse_mcp_token(token)
    assert parsed is not None
    return parsed[0]


def test_no_token_returns_401(api_client: TestClient) -> None:
    response = api_client.post("/mcp", json=mcp_envelope("tools/call", {"name": "calendar_list"}))
    assert response.status_code == 401
    assert _error_code(response) == "authentication_failed"
    assert response.headers.get("www-authenticate", "").lower().startswith("bearer")


def test_bad_token_returns_401(api_client: TestClient) -> None:
    response = mcp_call(api_client, "mrd_1_not-a-real-secret", "calendar_list")
    assert response.status_code == 401
    assert _error_code(response) == "authentication_failed"


def test_non_bearer_authorization_returns_401(api_client: TestClient, mcp_token: str) -> None:
    headers = mcp_headers(mcp_token, "tools/call", "calendar_list")
    headers["Authorization"] = f"Basic {mcp_token}"
    response = api_client.post(
        "/mcp",
        headers=headers,
        json=mcp_envelope("tools/call", {"name": "calendar_list"}),
    )
    assert response.status_code == 401
    assert _error_code(response) == "authentication_failed"


async def test_revoked_token_returns_401(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await McpTokenService().issue(session, username=username, label="revoke-me")
        token = issued.token
        ok = mcp_call(api_client, token, "calendar_list")
        assert ok.status_code == 200, ok.text
        mcp_structured(ok)

        async with session_scope(factory) as session:
            await McpTokenService().revoke(session, username=username, token_id=issued.token_id)
        # verify 有 60s 进程缓存；吊销后清掉，避免误把已吊销 token 当有效。
        reset_mcp_token_cache()

        denied = mcp_call(api_client, token, "calendar_list")
        assert denied.status_code == 401
        assert _error_code(denied) == "authentication_failed"
    finally:
        await engine.dispose()


async def test_last_used_at_updates_on_first_success(
    api_client: TestClient,
    mcp_token: str,
    integration_settings: Settings,
) -> None:
    token_id = _token_id(mcp_token)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            row = await session.get(McpToken, token_id)
            assert row is not None
            assert row.last_used_at is None

        first = mcp_call(api_client, mcp_token, "calendar_list")
        assert first.status_code == 200, first.text
        mcp_structured(first)

        async with session_scope(factory) as session:
            row = await session.get(McpToken, token_id)
            assert row is not None
            assert row.last_used_at is not None
            used_at = row.last_used_at

        second = mcp_call(api_client, mcp_token, "calendar_list")
        assert second.status_code == 200, second.text
        mcp_structured(second)

        async with session_scope(factory) as session:
            row = await session.get(McpToken, token_id)
            assert row is not None
            assert row.last_used_at == used_at
    finally:
        await engine.dispose()


def test_mcp_disabled_returns_404(api_client: TestClient, mcp_token: str) -> None:
    _prime_mcp(enabled=False)
    response = api_client.post(
        "/mcp",
        headers=mcp_headers(mcp_token, "tools/list"),
        json=mcp_envelope("tools/list"),
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_write_disabled_rejects_event_create_not_403(
    api_client: TestClient, mcp_token: str
) -> None:
    _prime_mcp(write_enabled=False)
    denied = mcp_call(api_client, mcp_token, "event_create", dict(_EVENT_CREATE))
    assert denied.status_code == 200, denied.text
    payload = parse_mcp_http(denied)
    result = payload.get("result")
    assert isinstance(result, dict), payload
    assert result.get("isError") is True
    assert "mcp_write_disabled" in _tool_error_text(denied)

    listing = mcp_call(api_client, mcp_token, "calendar_list")
    assert listing.status_code == 200, listing.text
    mcp_structured(listing)


def test_rate_limit_returns_429(api_client: TestClient, mcp_token: str) -> None:
    _prime_mcp(rate_limit_per_minute=2)
    reset_mcp_limiter()
    statuses: list[int] = []
    limited = None
    for _ in range(6):
        response = mcp_call(api_client, mcp_token, "calendar_list")
        statuses.append(response.status_code)
        if response.status_code == 429:
            limited = response
            break
    assert limited is not None, statuses
    assert _error_code(limited) == "rate_limited"


def test_event_search_clamps_limit_and_rejects_zero(api_client: TestClient, mcp_token: str) -> None:
    for index in range(3):
        args = dict(_EVENT_CREATE)
        args["summary"] = f"Auth fixture {index}"
        created = mcp_call(api_client, mcp_token, "event_create", args)
        assert created.status_code == 200, created.text
        mcp_structured(created)

    one = mcp_call(api_client, mcp_token, "event_search", {**_EVENT_WINDOW, "limit": 1})
    assert one.status_code == 200, one.text
    assert len(mcp_structured(one)["items"]) == 1

    capped = mcp_call(api_client, mcp_token, "event_search", {**_EVENT_WINDOW, "limit": 10000})
    assert capped.status_code == 200, capped.text
    items = mcp_structured(capped)["items"]
    assert len(items) == 3
    assert len(items) <= RuntimeSettings.defaults().mcp.max_limit

    zero = mcp_call(api_client, mcp_token, "event_search", {**_EVENT_WINDOW, "limit": 0})
    assert zero.status_code == 200, zero.text
    assert "invalid_payload" in _tool_error_text(zero)
