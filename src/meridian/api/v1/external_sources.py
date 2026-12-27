"""外部 CalDAV 源 REST：CRUD、连接测试、手动同步入队。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit, encode_cursor, time_id_cursor
from meridian.api.schemas import (
    ConnectionTestIn,
    ConnectionTestOut,
    DiscoveredCalendarOut,
    ExternalCollectionOut,
    ExternalCollectionPatchIn,
    ExternalSourceCreateIn,
    ExternalSourceOut,
    ExternalSourcePatchIn,
    PageOut,
    SyncEnqueueOut,
)
from meridian.api.schemas.admin import AdminSyncRunOut, AdminSyncRunOutcome
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.runs import ExternalSyncRunService
from meridian.domain.external_sources.schemas import ExternalCollectionView, ExternalSourceView
from meridian.domain.external_sources.service import UNSET, ExternalSourceService
from meridian.domain.jobs.service import JobService
from meridian.sync.client import CalDavClient, DavAuthError, DavClientError
from meridian.sync.discovery import discover_calendars

router = APIRouter(prefix="/external-sources", tags=["external-sources"])


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


def _app_secret(request: Request) -> str:
    secret: str = request.app.state.settings.app_secret
    return secret


def _source_out(view: ExternalSourceView) -> ExternalSourceOut:
    return ExternalSourceOut(
        id=view.id,
        name=view.name,
        kind=view.kind,
        base_url=view.base_url,
        username=view.username,
        sync_interval_seconds=view.sync_interval_seconds,
        enabled=view.enabled,
        last_sync_at=view.last_sync_at,
        last_success_at=view.last_success_at,
        last_error=view.last_error,
        consecutive_failures=view.consecutive_failures,
        stopped=view.stopped,
    )


def _collection_out(view: ExternalCollectionView) -> ExternalCollectionOut:
    return ExternalCollectionOut(
        id=view.id,
        remote_href=view.remote_href,
        remote_display_name=view.remote_display_name,
        local_collection_id=view.local_collection_id,
        enabled=view.enabled,
        last_sync_at=view.last_sync_at,
        last_error=view.last_error,
    )


@router.get("", summary="列出外部源", response_model=PageOut[ExternalSourceOut])
async def list_external_sources(
    request: Request, session: ApiSession, user: ApiUser
) -> PageOut[ExternalSourceOut]:
    rows = await ExternalSourceService().list_for_user(
        session, user_id=user.id, runtime=_runtime(request)
    )
    return PageOut(items=[_source_out(row) for row in rows], next_cursor=None)


@router.post("", summary="创建外部源", response_model=ExternalSourceOut, status_code=201)
async def create_external_source(
    body: ExternalSourceCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ExternalSourceOut:
    view = await ExternalSourceService().create(
        session,
        user_id=user.id,
        name=body.name,
        base_url=body.base_url,
        username=body.username,
        password=body.password,
        runtime=_runtime(request),
        app_secret=_app_secret(request),
        sync_interval_seconds=body.sync_interval_seconds,
    )
    return _source_out(view)


@router.post("/test-connection", summary="测试 CalDAV 连接", response_model=ConnectionTestOut)
async def test_connection(
    body: ConnectionTestIn,
    request: Request,
    user: ApiUser,
) -> ConnectionTestOut:
    runtime = _runtime(request)
    timeout = float(runtime.sync.request_timeout_seconds)
    async with CalDavClient(
        base_url=body.base_url,
        username=body.username,
        password=body.password,
        timeout_seconds=timeout,
    ) as client:
        try:
            calendars = await discover_calendars(client, body.base_url)
        except (DavAuthError, DavClientError) as exc:
            return ConnectionTestOut(ok=False, calendars=[], error=exc.message)
    return ConnectionTestOut(
        ok=True,
        calendars=[
            DiscoveredCalendarOut(
                href=item.href,
                display_name=item.display_name,
                supports_sync_collection=item.supports_sync_collection,
            )
            for item in calendars
        ],
        error=None,
    )


@router.get("/{source_id}", summary="外部源详情", response_model=ExternalSourceOut)
async def get_external_source(
    source_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ExternalSourceOut:
    view = await ExternalSourceService().get_owned(
        session, user_id=user.id, source_id=source_id, runtime=_runtime(request)
    )
    return _source_out(view)


@router.patch("/{source_id}", summary="更新外部源", response_model=ExternalSourceOut)
async def patch_external_source(
    source_id: int,
    body: ExternalSourcePatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ExternalSourceOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    view = await ExternalSourceService().update(
        session,
        user_id=user.id,
        source_id=source_id,
        runtime=_runtime(request),
        app_secret=_app_secret(request),
        name=fields.get("name", UNSET),
        base_url=fields.get("base_url", UNSET),
        username=fields.get("username", UNSET),
        password=fields.get("password", UNSET),
        enabled=fields.get("enabled", UNSET),
        sync_interval_seconds=fields.get("sync_interval_seconds", UNSET),
    )
    return _source_out(view)


@router.delete("/{source_id}", summary="删除外部源", status_code=204)
async def delete_external_source(
    source_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    await ExternalSourceService().soft_delete(
        session, user_id=user.id, source_id=source_id, runtime=_runtime(request)
    )
    response.status_code = 204
    return response


@router.get(
    "/{source_id}/collections",
    summary="列出外部集合",
    response_model=PageOut[ExternalCollectionOut],
)
async def list_external_collections(
    source_id: int,
    session: ApiSession,
    user: ApiUser,
) -> PageOut[ExternalCollectionOut]:
    rows = await ExternalSourceService().list_collections(
        session, user_id=user.id, source_id=source_id
    )
    return PageOut(items=[_collection_out(row) for row in rows], next_cursor=None)


@router.patch(
    "/{source_id}/collections/{collection_id}",
    summary="启用或禁用外部集合",
    response_model=ExternalCollectionOut,
)
async def patch_external_collection(
    source_id: int,
    collection_id: int,
    body: ExternalCollectionPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> ExternalCollectionOut:
    view = await ExternalSourceService().set_collection_enabled(
        session,
        user_id=user.id,
        source_id=source_id,
        collection_id=collection_id,
        enabled=body.enabled,
    )
    return _collection_out(view)


@router.get(
    "/{source_id}/runs", summary="查看自己的同步历史", response_model=PageOut[AdminSyncRunOut]
)
async def list_external_sync_runs(
    source_id: int,
    session: ApiSession,
    user: ApiUser,
    outcome: AdminSyncRunOutcome | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> PageOut[AdminSyncRunOut]:
    """按源查看当前用户的 CalDAV 或 ICS 同步历史。"""
    page_size = clamp_limit(limit)
    rows = await ExternalSyncRunService().list_page(
        session,
        user_id=user.id,
        source_id=source_id,
        before=time_id_cursor(cursor, time_key="started_at"),
        limit=page_size + 1,
        outcome=outcome,
    )
    page = rows[:page_size]
    next_cursor = None
    if len(rows) > page_size:
        last = page[-1]
        next_cursor = encode_cursor({"started_at": last.started_at.isoformat(), "id": last.id})
    return PageOut[AdminSyncRunOut](
        items=[AdminSyncRunOut.model_validate(row, from_attributes=True) for row in page],
        next_cursor=next_cursor,
    )


@router.post("/{source_id}/sync", summary="手动同步入队", response_model=SyncEnqueueOut)
async def enqueue_external_sync(
    source_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> SyncEnqueueOut:
    await ExternalSourceService().get_owned(
        session, user_id=user.id, source_id=source_id, runtime=_runtime(request)
    )
    item = await JobService().enqueue(
        session,
        "external_sync",
        payload={"source_id": source_id},
        trigger="manual",
        dedupe_key=f"external_sync:{source_id}",
        enqueued_by=f"user:{user.id}",
        actor_id=user.id,
    )
    return SyncEnqueueOut(queue_id=item.id, job_name=item.job_name, state=item.state)
