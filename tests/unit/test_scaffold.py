"""脚手架自检：应用能装配、系统端点可用、核心机制的基本约定成立。

这些测试的作用是确保 Phase 0 的骨架没有退化，随各阶段推进会被更具体的测试取代。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.core.errors import PreconditionFailedError
from meridian.core.hashing import content_hash, etag_for, parse_etag_list
from meridian.core.urls import join_public_url
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.domain.app_settings.version_info import get_version_info
from meridian.main import create_app
from meridian.mcp.settings import effective_mcp_enabled

pytestmark = pytest.mark.unit


def test_app_assembles_and_reports_health(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        version = client.get("/version").json()
        assert version["version"] == get_version_info().version
        assert version["dev_watermark"] is False
        assert version.get("hostname") is None
        info = client.get("/api/get-version-info").json()
        assert info["version"] == get_version_info().version
        assert "commit_id" in info
        assert isinstance(info["commit_offset"], int)


def test_version_includes_system_info_when_dev_watermark_on(settings: Settings) -> None:
    on = settings.model_copy(update={"dev_watermark": True})
    with TestClient(create_app(on)) as client:
        body = client.get("/version").json()
        assert body["dev_watermark"] is True
        assert body["python"]
        assert body["platform"]
        assert body["hostname"]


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


def test_mcp_follows_registry_enabled_flag() -> None:
    runtime = RuntimeSettings.defaults()
    assert runtime.mcp.enabled is True
    assert runtime.mcp.overlay_tools_enabled is True
    assert effective_mcp_enabled(runtime) is True
    disabled = replace(runtime, mcp=replace(runtime.mcp, enabled=False))
    assert effective_mcp_enabled(disabled) is False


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


def test_join_public_url_strips_and_joins() -> None:
    assert join_public_url("https://example.test/") == "https://example.test"
    assert join_public_url("https://example.test", "/dav/calendars/") == (
        "https://example.test/dav/calendars/"
    )


def test_security_headers_read_snapshot(settings: Settings) -> None:
    runtime = RuntimeSettings.defaults()
    primed = replace(
        runtime,
        security=replace(runtime.security, require_https=True),
        widget=replace(runtime.widget, frame_ancestors="https://home.example"),
    )
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        prime_snapshot_cache(primed)
        health = client.get("/health")
        assert health.status_code == 200
        assert "strict-transport-security" in health.headers
        version = client.get("/version")
        assert version.status_code == 200
        widget = client.get("/widget/")
        assert "frame-ancestors https://home.example" in widget.headers.get(
            "content-security-policy", ""
        )
        assert widget.headers.get("referrer-policy") == "no-referrer"


def test_require_https_rejects_http_and_spoofed_forwarded_proto(settings: Settings) -> None:
    runtime = RuntimeSettings.defaults()
    primed = replace(runtime, security=replace(runtime.security, require_https=True))
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        prime_snapshot_cache(primed)
        blocked = client.get("/version")
        assert blocked.status_code == 400
        assert blocked.json()["error"]["code"] == "https_required"
        spoofed = client.get("/version", headers={"X-Forwarded-Proto": "https"})
        assert spoofed.status_code == 400
        assert spoofed.json()["error"]["code"] == "https_required"
        health = client.get("/health")
        assert health.status_code == 200


def test_frozen_clock_resolves_today_in_user_timezone(frozen_clock: FrozenClock) -> None:
    # 2026-08-17 10:45 +08:00 → UTC 是 02:45 同日
    assert frozen_clock.today_in("Asia/Shanghai").isoformat() == "2026-08-17"
    # 但在西半球仍是前一天 —— Today 视图必须按用户时区判断
    assert frozen_clock.today_in("America/Toronto").isoformat() == "2026-08-16"

    frozen_clock.advance(timedelta(hours=14))
    assert frozen_clock.today_in("Asia/Shanghai").isoformat() == "2026-08-18"
