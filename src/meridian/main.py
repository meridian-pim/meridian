"""FastAPI 应用装配。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from meridian import __version__
from meridian.core.config import Settings, get_settings
from meridian.core.errors import MeridianError
from meridian.core.logging import (
    bind_request_context,
    clear_request_context,
    configure_logging,
    get_logger,
)
from meridian.dav.errors import RequestBodyTooLarge, exception_to_response
from meridian.dav.middleware import dav_logging_middleware
from meridian.dav.router import router as dav_router
from meridian.dav.webdav.depth import InfiniteDepthNotAllowed
from meridian.db.session import create_engine, create_session_factory

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings)
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    if settings.auto_migrate:
        from meridian.db.migrate import upgrade_head

        await asyncio.to_thread(upgrade_head)
    log.info(
        "meridian.startup",
        version=__version__,
        scheduler_enabled=settings.scheduler_enabled,
        mcp_enabled=settings.mcp_enabled,
        dav_debug_log=settings.dav_debug_log,
    )
    app.state.scheduler = None
    if settings.scheduler_enabled:
        from meridian.jobs.scheduler import create_scheduler

        sched = create_scheduler(settings, app.state.session_factory)
        await sched.start()
        app.state.scheduler = sched
    try:
        yield
    finally:
        running = getattr(app.state, "scheduler", None)
        if running is not None:
            await running.stop()
            app.state.scheduler = None
        await engine.dispose()
        log.info("meridian.shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="Meridian",
        description="自托管 CalDAV / CardDAV 个人信息管理服务器",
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

    return app


def _is_dav_path(path: str) -> bool:
    return path.startswith("/dav") or path.startswith("/.well-known") or path.startswith("/compat")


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
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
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
    }

    @app.exception_handler(MeridianError)
    async def handle_domain_error(request: Request, exc: MeridianError) -> Response:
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
        return JSONResponse(
            status_code=200,
            content={"status": "ok", "database": "ok", "base_url": settings.base_url},
        )

    @app.get("/version", tags=["system"], summary="版本信息")
    async def version() -> dict[str, str]:
        return {"name": "meridian", "version": __version__, "base_url": settings.base_url}
