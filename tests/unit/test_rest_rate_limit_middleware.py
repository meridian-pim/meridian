"""REST 限流中间件通过完整 ASGI 栈返回标准错误。"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from meridian.api import middleware
from meridian.core.config import Settings
from meridian.core.errors import RateLimitedError
from meridian.core.rate_limit import AuthRateLimiter
from meridian.main import create_app

pytestmark = pytest.mark.unit


def test_rest_middleware_limit_is_429_with_standard_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    limiter = AuthRateLimiter(max_per_minute=2, max_failures=10, lockout_seconds=60)
    monkeypatch.setattr(middleware, "get_limiter", lambda **_: limiter)
    audit = AsyncMock()
    monkeypatch.setattr("meridian.main._try_audit_rate_limited", audit)
    app = create_app(settings)

    @app.get("/api/v1/test-limit")
    async def endpoint() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/api/v1/test-limit").status_code == 200
    assert client.get("/api/v1/test-limit").status_code == 200
    for _ in range(2):
        response = client.get("/api/v1/test-limit")
        assert response.status_code == 429
        assert response.json() == {
            "error": {"code": "rate_limited", "message": "请求过于频繁", "detail": {}}
        }
        assert response.headers["x-request-id"]
    assert audit.await_count == 2
    first = audit.await_args_list[0].args[1]
    second = audit.await_args_list[1].args[1]
    assert isinstance(first, RateLimitedError)
    assert first.onset_identity is not None
    assert second.onset_identity is None
