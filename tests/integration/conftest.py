"""集成测试标记与 REST 共用 fixture。数据库引擎 fixture 在 tests/conftest.py。"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from meridian.core.config import Settings
from meridian.core.rate_limit import reset_limiter
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.mcp_tokens.service import McpTokenService, reset_mcp_token_cache
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.service import WidgetTokenService, reset_widget_token_cache
from meridian.main import create_app
from meridian.mcp.auth import reset_mcp_limiter
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Iterator[None]:
    reset_limiter()
    reset_mcp_limiter()
    reset_mcp_token_cache()
    reset_widget_token_cache()
    yield
    reset_limiter()
    reset_mcp_limiter()
    reset_mcp_token_cache()
    reset_widget_token_cache()


@pytest.fixture
def api_app(integration_settings: Settings, migrated_database: None) -> FastAPI:
    del migrated_database
    return create_app(integration_settings)


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as client:
        yield client


@pytest.fixture
async def api_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"api-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
        return username, password
    finally:
        await engine.dispose()


@pytest.fixture
async def other_api_account(
    integration_settings: Settings, migrated_database: None
) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"api-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
        return username, password
    finally:
        await engine.dispose()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("meridian_csrf")
    assert token
    return {"X-CSRF-Token": token}


def login(client: TestClient, account: tuple[str, str]) -> dict[str, str]:
    username, password = account
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return csrf_headers(client)


MCP_PROTOCOL_VERSION = "2026-07-28"
_PROTOCOL_VERSION_META = "io.modelcontextprotocol/protocolVersion"
_CLIENT_CAPABILITIES_META = "io.modelcontextprotocol/clientCapabilities"
_CLIENT_INFO_META = "io.modelcontextprotocol/clientInfo"


@pytest.fixture
async def mcp_token(integration_settings: Settings, api_account: tuple[str, str]) -> str:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await McpTokenService().issue(session, username=username, label="test")
            return issued.token
    finally:
        await engine.dispose()


@pytest.fixture
async def widget_token(integration_settings: Settings, api_account: tuple[str, str]) -> str:
    username, _password = api_account
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            issued = await WidgetTokenService().issue(session, username=username, label="kiosk")
            return issued.token
    finally:
        await engine.dispose()


def mcp_headers(token: str, method: str, name: str | None = None) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
        "MCP-Method": method,
    }
    if name is not None:
        headers["MCP-Name"] = name
    return headers


def mcp_envelope(
    method: str, params: dict[str, object] | None = None, request_id: int = 1
) -> dict[str, object]:
    payload: dict[str, object] = dict(params or {})
    meta = payload.get("_meta")
    if not isinstance(meta, dict):
        meta = {}
        payload["_meta"] = meta
    meta.setdefault(_PROTOCOL_VERSION_META, MCP_PROTOCOL_VERSION)
    meta.setdefault(_CLIENT_CAPABILITIES_META, {})
    meta.setdefault(_CLIENT_INFO_META, {"name": "meridian-tests", "version": "0"})
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": payload}


def parse_mcp_http(response: Any) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        body: dict[str, Any] = response.json()
        return body
    text = response.text
    for line in text.splitlines():
        if line.startswith("data: "):
            parsed: dict[str, Any] = json.loads(line[6:])
            return parsed
    msg = f"unparseable MCP response: {text[:500]}"
    raise AssertionError(msg)


def mcp_call(
    client: TestClient,
    token: str,
    tool: str,
    arguments: dict[str, object] | None = None,
) -> Any:
    body = mcp_envelope("tools/call", {"name": tool, "arguments": arguments or {}})
    return client.post("/mcp", headers=mcp_headers(token, "tools/call", tool), json=body)


def mcp_structured(response: Any) -> dict[str, Any]:
    """解析 tools/call 成功结果；isError 时抛出带原文的 AssertionError。"""
    payload = parse_mcp_http(response)
    if "error" in payload:
        msg = f"MCP JSON-RPC error: {payload['error']}"
        raise AssertionError(msg)
    result = payload.get("result")
    if not isinstance(result, dict):
        msg = f"MCP missing result: {payload}"
        raise AssertionError(msg)
    if result.get("isError"):
        content = result.get("content") or []
        texts = [item.get("text", "") for item in content if isinstance(item, dict)]
        msg = "MCP tool error: " + (" ".join(texts) or str(result))
        raise AssertionError(msg)
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    return result


@pytest.fixture
def migration_database(integration_settings: Settings) -> Iterator[str]:
    """创建随机名称的独立数据库，测试结束只删除本次创建的数据库。"""
    url = make_url(str(integration_settings.database_url))
    name = f"meridian_migration_{uuid.uuid4().hex}"
    admin_url = url.set(database="postgres").render_as_string(hide_password=False)
    test_url = url.set(database=name).render_as_string(hide_password=False)

    async def execute_admin(sql: str) -> None:
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as connection:
                await connection.execute(text(sql))
        finally:
            await engine.dispose()

    # 不复用已有数据库：名称冲突时 CREATE 失败，绝不删除或修改现有库。
    asyncio.run(execute_admin(f'CREATE DATABASE "{name}"'))
    try:
        yield test_url
    finally:
        asyncio.run(execute_admin(f'DROP DATABASE "{name}"'))
