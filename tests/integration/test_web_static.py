"""生产静态挂载接入完整 create_app：不得吞掉 API / DAV / 探针。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.main import create_app

pytestmark = pytest.mark.integration

_INDEX = "<!doctype html><title>Meridian SPA</title>"


def _fake_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(_INDEX, encoding="utf-8")
    (assets / "x.js").write_text("console.log(1);\n", encoding="utf-8")
    return dist


def _assert_not_spa(text: str, content_type: str) -> None:
    assert _INDEX not in text
    assert "text/html" not in content_type


def test_app_starts_without_dist(
    integration_settings: Settings, migrated_database: None, tmp_path: Path
) -> None:
    del migrated_database
    app = create_app(integration_settings, dist_dir=tmp_path / "missing")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}
        assert client.get("/ready").status_code == 200
        assert client.get("/app").status_code == 404
        assert client.get("/admin").status_code == 404
        assert client.get("/widget/").status_code == 404
        assert client.get("/", follow_redirects=False).status_code == 404
        openapi = client.get("/api/openapi.json")
        assert openapi.status_code == 200
        _assert_not_spa(openapi.text, openapi.headers.get("content-type", ""))
        calendars = client.get("/api/v1/calendars")
        _assert_not_spa(calendars.text, calendars.headers.get("content-type", ""))
        dav = client.options("/dav/")
        assert dav.status_code == 200
        assert "DAV" in dav.headers
        _assert_not_spa(dav.text, dav.headers.get("content-type", ""))


def test_spa_fallback_with_fake_dist(
    integration_settings: Settings, migrated_database: None, tmp_path: Path
) -> None:
    del migrated_database
    dist = _fake_dist(tmp_path)
    app = create_app(integration_settings, dist_dir=dist)
    with TestClient(app) as client:
        page = client.get("/app/anything")
        assert page.status_code == 200
        assert page.text == _INDEX
        assert page.headers["cache-control"] == "no-cache"

        asset = client.get("/assets/x.js")
        assert asset.status_code == 200
        assert asset.text == "console.log(1);\n"
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"

        redirected = client.get("/", follow_redirects=False)
        assert redirected.status_code == 302
        assert redirected.headers["location"] == "/app/"

        for public in ("/login", "/forbidden", "/setup"):
            page = client.get(public)
            assert page.status_code == 200, public
            assert page.text == _INDEX
            assert page.headers["cache-control"] == "no-cache"

        runtime = RuntimeSettings.defaults()
        primed = replace(
            runtime,
            widget=replace(runtime.widget, frame_ancestors="https://home.example"),
        )
        prime_snapshot_cache(primed)
        widget = client.get("/widget/")
        assert widget.status_code == 200
        assert widget.text == _INDEX
        assert "frame-ancestors https://home.example" in widget.headers.get(
            "content-security-policy", ""
        )
        assert widget.headers.get("referrer-policy") == "no-referrer"


def test_fallback_does_not_swallow_api_health_dav(
    integration_settings: Settings, migrated_database: None, tmp_path: Path
) -> None:
    del migrated_database
    app = create_app(integration_settings, dist_dir=_fake_dist(tmp_path))
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}
        _assert_not_spa(health.text, health.headers.get("content-type", ""))

        openapi = client.get("/api/openapi.json")
        assert openapi.status_code == 200
        _assert_not_spa(openapi.text, openapi.headers.get("content-type", ""))

        calendars = client.get("/api/v1/calendars")
        assert calendars.status_code != 200 or "application/json" in calendars.headers.get(
            "content-type", ""
        )
        _assert_not_spa(calendars.text, calendars.headers.get("content-type", ""))

        dav = client.options("/dav/")
        assert dav.status_code == 200
        assert "DAV" in dav.headers
        _assert_not_spa(dav.text, dav.headers.get("content-type", ""))
        dav_get = client.get("/dav/")
        _assert_not_spa(dav_get.text, dav_get.headers.get("content-type", ""))

        well_known = client.get("/.well-known/caldav", follow_redirects=False)
        assert well_known.status_code == 301
        _assert_not_spa(well_known.text, well_known.headers.get("content-type", ""))
