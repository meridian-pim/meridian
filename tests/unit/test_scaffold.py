"""脚手架自检：应用能装配、系统端点可用、核心机制的基本约定成立。

这些测试的作用是确保 Phase 0 的骨架没有退化，随各阶段推进会被更具体的测试取代。
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from meridian import __version__
from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.core.errors import PreconditionFailedError
from meridian.core.hashing import content_hash, etag_for, parse_etag_list
from meridian.main import create_app

pytestmark = pytest.mark.unit


def test_app_assembles_and_reports_health(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/version").json()["version"] == __version__


def test_domain_errors_map_to_http_status(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/boom")
    async def boom() -> None:
        raise PreconditionFailedError("etag 不匹配", expected='"abc"')

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 412
    body = response.json()["error"]
    assert body["code"] == "precondition_failed"
    assert body["detail"] == {"expected": '"abc"'}


def test_app_secret_must_be_strong() -> None:
    with pytest.raises(ValueError, match="APP_SECRET"):
        Settings(
            database_url="postgresql+asyncpg://u:p@localhost/db",
            app_secret="short",
        )


def test_mcp_disables_itself_without_a_secret() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost/db",
        app_secret="0" * 64,
        mcp_enabled=True,
        mcp_secret="",
    )
    assert settings.mcp_enabled is False


def test_mcp_secret_must_be_strong_when_enabled() -> None:
    with pytest.raises(ValueError, match="MCP_SECRET"):
        Settings(
            database_url="postgresql+asyncpg://u:p@localhost/db",
            app_secret="0" * 64,
            mcp_enabled=True,
            mcp_secret="abc",
        )


def test_etag_is_strong_and_derived_from_content() -> None:
    etag = etag_for(content_hash(b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"))

    assert etag.startswith('"') and etag.endswith('"')
    assert not etag.startswith("W/")
    assert len(etag) == 34  # 32 hex + 两个引号


def test_etag_header_parsing() -> None:
    assert parse_etag_list(None) is None
    assert parse_etag_list("*") == ["*"]
    # 个别客户端会把收到的 strong ETag 加上 W/ 再发回来
    assert parse_etag_list('W/"abc", "def"') == ['"abc"', '"def"']


def test_frozen_clock_resolves_today_in_user_timezone(frozen_clock: FrozenClock) -> None:
    # 2026-08-17 10:45 +08:00 → UTC 是 02:45 同日
    assert frozen_clock.today_in("Asia/Shanghai").isoformat() == "2026-08-17"
    # 但在西半球仍是前一天 —— Today 视图必须按用户时区判断
    assert frozen_clock.today_in("America/Toronto").isoformat() == "2026-08-16"

    frozen_clock.advance(timedelta(hours=14))
    assert frozen_clock.today_in("Asia/Shanghai").isoformat() == "2026-08-18"
