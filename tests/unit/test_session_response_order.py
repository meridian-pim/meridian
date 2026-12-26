"""HTTP 事务必须在响应发送前提交。"""

from __future__ import annotations

import logging
from collections.abc import MutableMapping
from typing import Any

import pytest
from fastapi import Depends, FastAPI

from meridian.api import deps as api_deps
from meridian.dav import deps as dav_deps
from meridian.domain.app_settings.service import AppSettingsService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["api", "dav"])
@pytest.mark.parametrize("failure", [None, "commit", "hook"])
async def test_session_commit_precedes_response(
    kind: str,
    failure: str | None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """共享同一事务；提交失败不发成功响应，提交后钩子失败不撤销成功。"""
    module = api_deps if kind == "api" else dav_deps
    events: list[str] = []
    sessions: list[object] = []

    class FakeSession:
        async def __aenter__(self) -> FakeSession:
            sessions.append(self)
            return self

        async def __aexit__(self, *args: object) -> None:
            events.append("close")

        async def commit(self) -> None:
            events.append("commit")
            if failure == "commit":
                raise RuntimeError("commit failed")

        async def rollback(self) -> None:
            events.append("rollback")

    async def hook(session: object) -> None:
        assert session is sessions[0]
        events.append("hook")
        if failure == "hook":
            raise RuntimeError("hook failed")

    async def runtime(*args: object) -> object:
        return object()

    monkeypatch.setattr(module, "run_after_commit_hooks", hook)
    app = FastAPI()
    app.state.session_factory = FakeSession
    if kind == "api":
        monkeypatch.setattr(AppSettingsService, "get_snapshot", runtime)

        @app.get("/")
        async def endpoint(
            session: api_deps.ApiSession, user: object = Depends(api_deps.optional_user)
        ) -> dict[str, bool]:
            assert session is sessions[0]
            assert user is None
            return {"ok": True}
    else:
        monkeypatch.setattr(dav_deps, "current_runtime", runtime)

        class User:
            id = 1

        async def dav_auth(*args: object) -> User:
            return User()

        monkeypatch.setattr(dav_deps, "authenticate_request", dav_auth)

        @app.get("/")
        async def endpoint_dav(
            session: dav_deps.DavSession, user: object = Depends(dav_deps.current_user)
        ) -> dict[str, bool]:
            assert session is sessions[0]
            assert isinstance(user, User)
            return {"ok": True}

    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": [],
        "server": ("localhost", 80),
        "client": ("localhost", 1234),
    }
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        if message["type"] == "http.response.start":
            events.append(f"response:{message['status']}")
        sent.append(message)

    caplog.set_level(logging.ERROR)
    if failure == "commit":
        with pytest.raises(RuntimeError, match="commit failed"):
            await app(scope, receive, send)
        assert events.index("rollback") > events.index("commit")
        assert any(item.get("status") == 500 for item in sent)
        assert not any(item.get("status") == 200 for item in sent)
        assert "hook" not in events
    else:
        await app(scope, receive, send)
        assert events.index("commit") < events.index("response:200")
        assert events.index("hook") < events.index("response:200")
        assert "rollback" not in events
        if failure == "hook":
            assert "hook failed" in caplog.text
            assert "事务已提交" in caplog.text
    assert len(sessions) == 1
