"""把 Vue 构建产物挂到 FastAPI。

生产镜像里 ``dist/`` 与本包同目录（见 Dockerfile 第三阶段）。开发期由 Vite
dev server 提供 SPA，目录不存在是常态：打一条 info 后不挂任何路由，应用仍启动。
目录存在但缺少 ``index.html`` 视为构建损坏，启动期直接失败，避免每个请求 500。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from starlette.responses import FileResponse, RedirectResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from meridian.core.logging import get_logger

log = get_logger(__name__)

SPA_PREFIXES: tuple[str, ...] = ("/app", "/admin", "/widget")
PUBLIC_SPA_PATHS: tuple[str, ...] = ("/login", "/forbidden", "/setup")
ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"
INDEX_CACHE_CONTROL = "no-cache"
DEFAULT_DIST_DIR = Path(__file__).resolve().parent / "dist"

# 根级静态文件不得盖住已有系统 / API / DAV 路由。
_RESERVED_ROOT_NAMES = frozenset(
    {
        "api",
        "dav",
        "compat",
        "mcp",
        "health",
        "ready",
        "version",
        "app",
        "admin",
        "widget",
        "assets",
        "login",
        "forbidden",
        "setup",
    }
)


class ImmutableStaticFiles(StaticFiles):
    """为 Vite 内容哈希后的 ``/assets`` 加上长期不可变缓存头。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code in {200, 304}:
            response.headers["Cache-Control"] = ASSET_CACHE_CONTROL
        return response


def mount_web(app: FastAPI, dist_dir: Path | None = None) -> None:
    """挂载前端产物；``dist_dir`` 为 ``None`` 时用包内默认路径。

    必须在其余路由（含 ``/mcp``）注册之后调用，避免 SPA fallback 抢先匹配。
    回退只挂在 ``/app`` ``/admin`` ``/widget``，不是根上的 ``/{path:path}``。
    """
    resolved = (dist_dir if dist_dir is not None else DEFAULT_DIST_DIR).expanduser().resolve()
    if not resolved.is_dir():
        log.info("meridian.web.dist_absent", dist=str(resolved))
        return

    index_html = resolved / "index.html"
    if not index_html.is_file():
        raise FileNotFoundError(f"前端构建目录 {resolved} 存在但缺少 index.html，拒绝启动")
    index_html.read_bytes()

    assets_dir = resolved / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            ImmutableStaticFiles(directory=assets_dir, html=False, check_dir=True),
            name="web_assets",
        )

    for root_file in _iter_root_static_files(resolved):
        _add_root_file(app, root_file)

    async def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/app/", status_code=302)

    app.add_api_route(
        "/",
        root_redirect,
        methods=["GET"],
        include_in_schema=False,
        name="web_root_redirect",
    )

    for prefix in SPA_PREFIXES:
        _add_spa_routes(app, prefix=prefix, dist_dir=resolved, index_html=index_html)
    for path in PUBLIC_SPA_PATHS:
        _add_exact_spa(app, path=path, index_html=index_html)

    log.info(
        "meridian.web.mounted",
        dist=str(resolved),
        assets=assets_dir.is_dir(),
    )


def _iter_root_static_files(dist_dir: Path) -> list[Path]:
    files: list[Path] = []
    for child in sorted(dist_dir.iterdir(), key=lambda item: item.name):
        if not child.is_file() or child.is_symlink():
            continue
        if child.name == "index.html" or child.name.startswith("."):
            continue
        if child.name in _RESERVED_ROOT_NAMES:
            continue
        files.append(child)
    return files


def _add_root_file(app: FastAPI, file_path: Path) -> None:
    async def serve_root_file() -> FileResponse:
        return FileResponse(
            file_path,
            headers={"Cache-Control": INDEX_CACHE_CONTROL},
        )

    safe_name = file_path.name.replace(".", "_")
    serve_root_file.__name__ = f"web_root_{safe_name}"
    serve_root_file.__qualname__ = serve_root_file.__name__
    app.add_api_route(
        f"/{file_path.name}",
        serve_root_file,
        methods=["GET"],
        include_in_schema=False,
        name=f"web_root_{safe_name}",
    )


def _add_spa_routes(app: FastAPI, *, prefix: str, dist_dir: Path, index_html: Path) -> None:
    real_files = _files_under_prefix(dist_dir, prefix)
    label = prefix.strip("/")

    async def spa_fallback(request: Request, path: str = "") -> Response:
        del path
        existing = real_files.get(request.url.path)
        if existing is not None:
            return FileResponse(existing)
        return FileResponse(
            index_html,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": INDEX_CACHE_CONTROL},
        )

    spa_fallback.__name__ = f"spa_fallback_{label}"
    spa_fallback.__qualname__ = spa_fallback.__name__
    app.add_api_route(
        prefix,
        spa_fallback,
        methods=["GET"],
        include_in_schema=False,
        name=f"web_spa_{label}",
    )
    app.add_api_route(
        f"{prefix}/",
        spa_fallback,
        methods=["GET"],
        include_in_schema=False,
        name=f"web_spa_{label}_slash",
    )
    app.add_api_route(
        f"{prefix}/{{path:path}}",
        spa_fallback,
        methods=["GET"],
        include_in_schema=False,
        name=f"web_spa_{label}_path",
    )


def _add_exact_spa(app: FastAPI, *, path: str, index_html: Path) -> None:
    label = path.strip("/")

    async def spa_page() -> FileResponse:
        return FileResponse(
            index_html,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": INDEX_CACHE_CONTROL},
        )

    spa_page.__name__ = f"spa_page_{label}"
    spa_page.__qualname__ = spa_page.__name__
    app.add_api_route(
        path,
        spa_page,
        methods=["GET"],
        include_in_schema=False,
        name=f"web_spa_{label}",
    )


def _files_under_prefix(dist_dir: Path, prefix: str) -> dict[str, Path]:
    """启动时扫一遍 ``dist/<prefix>/``，请求路径只查这张表，避免目录穿越。"""
    root = dist_dir / prefix.lstrip("/")
    mapping: dict[str, Path] = {}
    if not root.is_dir():
        return mapping
    dist_resolved = dist_dir.resolve()
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(dist_resolved):
            continue
        url = "/" + resolved.relative_to(dist_resolved).as_posix()
        mapping[url] = resolved
    return mapping
