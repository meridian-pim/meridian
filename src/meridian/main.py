"""FastAPI 应用装配。"""

from __future__ import annotations  # noqa: I001

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
import platform
import socket
import sys
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from meridian import __version__
from meridian.core.config import Settings, get_settings
from meridian.core.errors import InvalidPayloadError, MeridianError, RateLimitedError
from meridian.core.logging import (
    bind_error_log_session_factory,
    bind_request_context,
    clear_request_context,
    configure_logging,
    get_logger,
)
from meridian.core.urls import join_public_url
from meridian.dav.errors import RequestBodyTooLarge, exception_to_response
from meridian.dav.middleware import dav_logging_middleware
from meridian.dav.router import router as dav_router
from meridian.dav.webdav.depth import InfiniteDepthNotAllowed
from meridian.db.session import (
    create_bootstrap_engine,
    create_engine,
    create_session_factory,
    session_scope,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import load_live_snapshot

log = get_logger(__name__)


class VersionOut(BaseModel):
    name: str
    version: str
    base_url: str
    dev_watermark: bool
    python: str | None = None
    platform: str | None = None
    hostname: str | None = None
    git_commit: str | None = None


class VersionInfoOut(BaseModel):
    """任意环境可查的运行版本（源码 git / 镜像嵌入戳 / ``dev`` 站位）。"""

    version: str
    commit_id: str | None
    commit_offset: int


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """仅在正式服务进程中监测生命周期，嵌入式调用和普通请求不产生报告。"""
    journal = getattr(app.state, "crash_journal", None)
    async with journal.lifespan() if journal else nullcontext(), _app_lifespan(app):
        yield


@asynccontextmanager
async def _app_lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.started_at = datetime.now(UTC)
    settings: Settings = app.state.settings
    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.domain.app_settings.service import (
        AppSettingsService,
        capture_boot_restart_values,
    )
    from meridian.jobs.scheduler import bind_scheduler_deps, create_scheduler, get_active_scheduler
    from meridian.mcp.settings import effective_mcp_enabled

    if settings.db_preflight:
        from meridian.db.bootstrap import DatabaseBootstrapError, prepare_database

        try:
            await prepare_database(settings)
        except DatabaseBootstrapError as exc:
            log.error("meridian.startup.database_failed", error=exc.message)
            raise SystemExit(exc.message) from exc

    runtime = RuntimeSettings.defaults()
    bootstrap_engine = create_bootstrap_engine(settings)
    try:
        factory_boot = create_session_factory(bootstrap_engine)
        try:
            async with session_scope(factory_boot) as session:
                runtime = await AppSettingsService().get_snapshot(session)
        except Exception as exc:
            if settings.db_preflight:
                raise
            log.warning("meridian.startup.runtime_settings_failed", error=str(exc))
            runtime = RuntimeSettings.defaults()
        capture_boot_restart_values(runtime)
    finally:
        await bootstrap_engine.dispose()

    engine = create_engine(
        settings,
        pool_size=runtime.db.pool_size,
        max_overflow=runtime.db.max_overflow,
        echo=runtime.db.echo,
    )
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    from meridian.dav.client_stats import bind_session_factory, flush_client_stats

    bind_session_factory(app.state.session_factory)
    bind_error_log_session_factory(app.state.session_factory)
    configure_logging(
        log_level=runtime.logging.level,
        log_format=runtime.logging.format,
        error_log_level=runtime.logging.error_log_level,
    )
    try:
        from meridian.domain.plugin_settings.service import PluginSettingsService

        async with session_scope(app.state.session_factory) as session:
            await PluginSettingsService().hydrate_enabled(session)
        from meridian.plugins.catalog import remember_installations

        async with session_scope(app.state.session_factory) as session:
            await remember_installations(session)
    except Exception as exc:
        log.warning("meridian.startup.plugin_enabled_hydrate_failed", error=str(exc))
    log.info(
        "meridian.startup",
        version=__version__,
        scheduler_enabled=settings.scheduler_enabled,
        mcp_enabled=effective_mcp_enabled(runtime),
        plugins=app.state.plugins.ids(),
    )
    bind_scheduler_deps(settings, app.state.session_factory)
    app.state.scheduler = None
    app.state.job_worker = None
    if settings.scheduler_enabled and runtime.scheduler.enabled:
        sched = create_scheduler(settings, app.state.session_factory, runtime)
        await sched.start()
        app.state.scheduler = sched
    if settings.scheduler_enabled:
        from meridian.jobs.runtime import JobWorker

        started_worker = JobWorker(settings, app.state.session_factory)
        await started_worker.start()
        app.state.job_worker = started_worker
    try:
        mcp_http = getattr(app.state, "mcp_http_app", None)
        if mcp_http is not None:
            async with mcp_http.router.lifespan_context(mcp_http):
                yield
        else:
            yield
    finally:
        stopping_worker = getattr(app.state, "job_worker", None)
        if stopping_worker is not None:
            await stopping_worker.stop()
            app.state.job_worker = None
        running = get_active_scheduler()
        if running is not None:
            await running.stop()
            app.state.scheduler = None
        try:
            await flush_client_stats()
        except Exception as exc:
            log.warning("meridian.shutdown.client_stats_flush_failed", error=str(exc))
        bind_session_factory(None)
        bind_error_log_session_factory(None)
        await engine.dispose()
        log.info("meridian.shutdown")


def create_app(settings: Settings | None = None, *, dist_dir: Path | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(log_level=settings.log_level, log_format=settings.log_format)

    app = FastAPI(
        title="Meridian",
        description=(
            "自托管 CalDAV / CardDAV 个人信息管理服务器。"
            " REST 错误体统一为"
            ' `{"error": {"code", "message", "detail"}}`。'
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        redirect_slashes=False,
    )
    app.state.settings = settings

    _register_middleware(app)
    _register_exception_handlers(app)
    _register_system_routes(app, settings)
    app.include_router(dav_router)
    from meridian.api.v1 import api_v1_router

    app.include_router(api_v1_router)
    import meridian.jobs.tasks  # noqa: F401
    from meridian.mcp.auth import set_plugin_write_tools
    from meridian.mcp.context import bind_host_app
    from meridian.mcp.server import mount_mcp
    from meridian.plugins.errors import PluginStartupError
    from meridian.plugins.loader import prepare_plugins
    from meridian.plugins.mount import (
        apply_plugin_jobs,
        apply_plugin_search_live,
        mount_plugin_http,
        prepare_plugin_jobs,
    )
    from meridian.web.static import mount_web

    try:
        with prepare_plugins(
            extra_dir=settings.meridian_plugins_dir,
            safe_mode=settings.meridian_plugins_safe_mode,
            failure_mode=settings.meridian_plugins_failure_mode,
        ) as registry:
            apply_plugin_search_live()
            jobs = prepare_plugin_jobs()
            mount_plugin_http(app)
            write_tools = mount_mcp(app)
            # SPA fallback 必须在 API、DAV 和 MCP 路由之后注册。
            mount_web(app, dist_dir=dist_dir)
            apply_plugin_jobs(jobs)
    except PluginStartupError as exc:
        exc.report(log.error, "meridian.startup.plugins_failed")
        raise SystemExit(exc.operator_message) from None
    app.state.plugins = registry
    set_plugin_write_tools(write_tools)
    bind_host_app(app)

    return app


_HTTPS_EXEMPT_PATHS = frozenset({"/health", "/ready"})

# pydantic 的 loc 头一段是取值位置，对表单定位没有意义，压平字段路径时去掉。
_VALIDATION_LOC_PREFIXES = frozenset({"body", "query", "path", "header", "cookie"})


def _is_dav_path(path: str) -> bool:
    return path.startswith("/dav") or path.startswith("/.well-known") or path.startswith("/compat")


async def _try_audit_rate_limited(request: Request, exc: RateLimitedError) -> None:
    from meridian.api.deps import client_ip
    from meridian.domain.audit.throttle import source_for_path, try_record_rate_limited
    from meridian.domain.plugin_api_tokens.service import token_audit_user_agent

    await try_record_rate_limited(
        getattr(request.app.state, "session_factory", None),
        exc,
        source=source_for_path(request.url.path),
        ip=client_ip(request),
        user_agent=token_audit_user_agent(request.headers.get("user-agent")),
    )


def _request_is_https(request: Request) -> bool:
    """是否视为 HTTPS。

    用 ASGI 的 ``url.scheme``，不直接读客户端的 ``X-Forwarded-Proto``。
    反代改写由 uvicorn ``ProxyHeadersMiddleware`` 按 ``FORWARDED_ALLOW_IPS``
    过滤后再反映到 scheme。
    """
    return request.url.scheme == "https"


async def _rest_rate_limited_response(request: Request, exc: RateLimitedError) -> Response:
    """限流可能发生在异常处理器之外的中间件，统一审计和错误体。"""
    await _try_audit_rate_limited(request, exc)
    return JSONResponse(
        status_code=429,
        content={"error": {"code": exc.code, "message": exc.message, "detail": exc.detail}},
    )


async def _live_snapshot(request: Request) -> RuntimeSettings:
    return await load_live_snapshot(getattr(request.app.state, "session_factory", None))


def _device_check_path(path: str) -> bool:
    return path.startswith("/api/v1/plugins/") and path.rstrip("/").endswith(
        ("/device/identity", "/catalog/lookup")
    )


def _register_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def dav_logging(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if _is_dav_path(request.url.path):
            return await dav_logging_middleware(request, call_next)
        return await call_next(request)

    @app.middleware("http")
    async def rest_rate_limit(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        from meridian.api.middleware import rest_rate_limit_middleware

        try:
            return await rest_rate_limit_middleware(request, call_next)
        except RateLimitedError as exc:
            return await _rest_rate_limited_response(request, exc)

    @app.middleware("http")
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        if _device_check_path(request.url.path):
            # 设备复核不回显调用方提供的请求标识。
            request_id = uuid.uuid4().hex[:16]
        bind_request_context(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )
        try:
            response = await call_next(request)
        finally:
            clear_request_context()
        response.headers["X-Request-ID"] = request_id
        return response

    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        snapshot = await _live_snapshot(request)
        path = request.url.path
        device_headers = (
            {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
            if _device_check_path(path)
            else {}
        )
        if (
            snapshot.security.require_https
            and not _request_is_https(request)
            and path not in _HTTPS_EXEMPT_PATHS
        ):
            return JSONResponse(
                status_code=400,
                headers=device_headers,
                content={
                    "error": {
                        "code": "https_required",
                        "message": "本实例要求 HTTPS",
                        "detail": {},
                    }
                },
            )
        response = await call_next(request)
        response.headers.update(device_headers)
        if path == "/widget" or path.startswith("/widget/"):
            response.headers["Content-Security-Policy"] = (
                f"frame-ancestors {snapshot.widget.frame_ancestors}"
            )
        if (
            path == "/widget"
            or path.startswith("/widget/")
            or path == "/api/v1/widget"
            or path.startswith("/api/v1/widget/")
        ):
            response.headers["Referrer-Policy"] = "no-referrer"
        if snapshot.security.require_https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


def _register_exception_handlers(app: FastAPI) -> None:
    status_by_code = {
        "not_found": 404,
        "conflict": 409,
        "precondition_failed": 412,
        "precondition_required": 428,
        "read_only_collection": 403,
        "permission_denied": 403,
        "authentication_failed": 401,
        "invalid_payload": 400,
        "unsupported_component": 415,
        "resource_too_large": 413,
        "quota_exceeded": 507,
        "invalid_sync_token": 403,
        "rate_limited": 429,
        "external_sync_failed": 502,
        "unknown_setting": 400,
        "invalid_setting": 400,
        "unknown_job": 400,
        "job_conflict": 409,
        "invalid_job": 400,
        "setup_already_complete": 409,
    }

    @app.exception_handler(MeridianError)
    async def handle_domain_error(request: Request, exc: MeridianError) -> Response:
        if isinstance(exc, RateLimitedError):
            if _is_dav_path(request.url.path):
                await _try_audit_rate_limited(request, exc)
                return exception_to_response(exc)
            return await _rest_rate_limited_response(request, exc)
        if _is_dav_path(request.url.path):
            return exception_to_response(exc)
        return JSONResponse(
            status_code=status_by_code.get(exc.code, 500),
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "detail": exc.detail,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
        """把 FastAPI 的 422 也套进统一错误体。

        默认的 ``{"detail": [...]}`` 是全 API 唯一一处不符合
        ``docs/04-url-namespace.md`` 「错误体统一」约定的形状，前端得为它单开一条
        解析分支。这里翻译成 ``validation_error``，并把字段路径压平成
        ``detail.fields``（``body.summary`` → ``summary``）供表单定位。
        """
        if _is_dav_path(request.url.path):
            return exception_to_response(InvalidPayloadError("请求体不合法"))
        if request.url.path.startswith("/api/v1/me/mcp-tokens"):
            # FastAPI 默认校验错误含原始输入，凭据请求不能回显未知键或值。
            return JSONResponse(
                status_code=422,
                content={
                    "error": {
                        "code": "validation_error",
                        "message": "MCP 凭据参数无效",
                        "detail": {},
                    }
                },
            )
        errors = jsonable_encoder(exc.errors())
        fields: dict[str, str] = {}
        for issue in errors:
            if not isinstance(issue, dict):
                continue
            location = issue.get("loc") or ()
            path = ".".join(
                str(part)
                for part in location
                if not (isinstance(part, str) and part in _VALIDATION_LOC_PREFIXES)
            )
            message = str(issue.get("msg", ""))
            if path and path not in fields:
                fields[path] = message
        first = next(
            (str(i.get("msg")) for i in errors if isinstance(i, dict) and i.get("msg")), ""
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": first or "请求参数校验失败",
                    "detail": {"fields": fields, "errors": errors},
                }
            },
        )

    @app.exception_handler(InfiniteDepthNotAllowed)
    async def handle_infinite_depth(_: Request, exc: InfiniteDepthNotAllowed) -> Response:
        return exception_to_response(exc)

    @app.exception_handler(RequestBodyTooLarge)
    async def handle_request_body_too_large(_: Request, exc: RequestBodyTooLarge) -> Response:
        return exception_to_response(exc)


def _register_system_routes(app: FastAPI, settings: Settings) -> None:
    @app.get("/health", tags=["system"], summary="存活探针")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["system"], summary="就绪探针（含数据库连通性）")
    async def ready() -> JSONResponse:
        from meridian.domain.app_settings.service import load_live_snapshot, pending_restart_keys

        engine = getattr(app.state, "engine", None)
        if engine is None:
            return JSONResponse(
                status_code=503,
                content={"status": "unready", "database": "missing"},
            )
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as exc:
            log.warning("meridian.ready.database_failed", error=str(exc))
            return JSONResponse(
                status_code=503,
                content={"status": "unready", "database": "error"},
            )
        snapshot = await load_live_snapshot(getattr(app.state, "session_factory", None))
        from meridian.plugins.loader import get_loaded_plugins

        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "database": "ok",
                "base_url": join_public_url(snapshot.server.base_url),
                "pending_restart": pending_restart_keys(snapshot),
                "restart_strategy": settings.restart_strategy,
                "plugins": get_loaded_plugins().ids(),
            },
        )

    @app.get("/version", tags=["system"], summary="版本信息")
    async def version() -> VersionOut:
        from meridian.domain.app_settings.version_info import get_version_info

        info = get_version_info()
        snapshot = await load_live_snapshot(getattr(app.state, "session_factory", None))
        if not settings.dev_watermark:
            return VersionOut(
                name="meridian",
                version=info.version,
                base_url=join_public_url(snapshot.server.base_url),
                dev_watermark=False,
                git_commit=info.commit_id,
            )
        return VersionOut(
            name="meridian",
            version=info.version,
            base_url=join_public_url(snapshot.server.base_url),
            dev_watermark=True,
            python=sys.version.split()[0],
            platform=platform.system(),
            hostname=socket.gethostname(),
            git_commit=info.commit_id,
        )

    @app.get("/api/get-version-info", tags=["system"], summary="运行版本（探针）")
    async def get_version_info_api() -> VersionInfoOut:
        from meridian.domain.app_settings.version_info import get_version_info

        info = get_version_info()
        return VersionInfoOut(
            version=info.version,
            commit_id=info.commit_id,
            commit_offset=info.commit_offset,
        )
