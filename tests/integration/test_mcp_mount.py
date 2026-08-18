"""MCP 挂载冒烟：鉴权与 calendar_list。完整用例见 test_mcp_auth.py / test_mcp_*.py。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from tests.integration.conftest import mcp_call, mcp_envelope, mcp_headers, parse_mcp_http

pytestmark = pytest.mark.integration


def test_mcp_requires_bearer(api_client: TestClient) -> None:
    response = api_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_mcp_disabled_returns_404(api_client: TestClient, mcp_token: str) -> None:
    runtime = RuntimeSettings.defaults()
    prime_snapshot_cache(replace(runtime, mcp=replace(runtime.mcp, enabled=False)))
    response = api_client.post(
        "/mcp",
        headers=mcp_headers(mcp_token, "tools/list"),
        json=mcp_envelope("tools/list"),
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_calendar_list_with_token(api_client: TestClient, mcp_token: str) -> None:
    response = mcp_call(api_client, mcp_token, "calendar_list")
    assert response.status_code == 200, response.text
    payload = parse_mcp_http(response)
    assert "result" in payload, payload
    structured = payload["result"].get("structuredContent") or payload["result"]
    calendars = structured.get("calendars")
    assert isinstance(calendars, list)
    assert any(item.get("slug") == "calendar" for item in calendars)
