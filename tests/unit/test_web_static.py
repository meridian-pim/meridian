"""前端静态挂载：不依赖 PostgreSQL，直接对 FastAPI 实例调用 mount_web。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from meridian.web.static import ASSET_CACHE_CONTROL, INDEX_CACHE_CONTROL, mount_web

pytestmark = pytest.mark.unit

_INDEX = "<!doctype html><title>Meridian SPA</title>"


def _fake_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(_INDEX, encoding="utf-8")
    (assets / "x.js").write_text("console.log(1);\n", encoding="utf-8")
    vditor = assets / "vditor" / "dist"
    vditor.mkdir(parents=True)
    (vditor / "index.css").write_text("/* vditor */\n", encoding="utf-8")
    (dist / "favicon.ico").write_bytes(b"ico")
    (dist / "app").mkdir()
    (dist / "app" / "hello.txt").write_text("real-file\n", encoding="utf-8")
    return dist


def test_mount_web_skips_missing_dist(tmp_path: Path) -> None:
    app = FastAPI()
    mount_web(app, dist_dir=tmp_path / "missing")
    with TestClient(app) as client:
        assert client.get("/app").status_code == 404
        assert client.get("/").status_code == 404
        assert client.get("/assets/x.js").status_code == 404


def test_mount_web_requires_index_html(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    app = FastAPI()
    with pytest.raises(FileNotFoundError, match=r"index\.html"):
        mount_web(app, dist_dir=dist)


def test_spa_fallback_assets_redirect_and_root_files(tmp_path: Path) -> None:
    dist = _fake_dist(tmp_path)
    app = FastAPI()
    mount_web(app, dist_dir=dist)
    with TestClient(app) as client:
        app_page = client.get("/app/calendar")
        assert app_page.status_code == 200
        assert app_page.text == _INDEX
        assert app_page.headers["cache-control"] == INDEX_CACHE_CONTROL
        assert "text/html" in app_page.headers["content-type"]

        assert client.get("/admin/users").text == _INDEX
        assert client.get("/widget").text == _INDEX
        assert client.get("/widget/").text == _INDEX

        real = client.get("/app/hello.txt")
        assert real.status_code == 200
        assert real.text == "real-file\n"

        asset = client.get("/assets/x.js")
        assert asset.status_code == 200
        assert asset.text == "console.log(1);\n"
        assert asset.headers["cache-control"] == ASSET_CACHE_CONTROL

        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 404
        assert _INDEX not in missing_asset.text

        vditor = client.get("/assets/vditor/dist/index.css")
        assert vditor.status_code == 200
        assert vditor.text == "/* vditor */\n"
        assert vditor.headers["cache-control"] == ASSET_CACHE_CONTROL

        favicon = client.get("/favicon.ico")
        assert favicon.status_code == 200
        assert favicon.content == b"ico"
        assert favicon.headers["cache-control"] == INDEX_CACHE_CONTROL

        redirected = client.get("/", follow_redirects=False)
        assert redirected.status_code == 302
        assert redirected.headers["location"] == "/app/"

        posted = client.post("/app/calendar")
        assert posted.status_code == 405
        assert _INDEX not in posted.text
