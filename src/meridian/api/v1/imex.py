"""导入导出 REST。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas import (
    IcsImportUrlIn,
    IcsSubscriptionCreateIn,
    IcsSubscriptionListOut,
    IcsSubscriptionOut,
    IcsSubscriptionPatchIn,
    IcsUnsubscribeIn,
    SyncEnqueueOut,
)
from meridian.api.schemas.misc import ImportResultOut
from meridian.core.errors import InvalidPayloadError
from meridian.db.types import CollectionType, JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.external_sources.schemas import IcsSubscriptionView
from meridian.domain.external_sources.service import UNSET, ExternalSourceService
from meridian.domain.imex.service import ImportExportService
from meridian.domain.jobs.service import JobService
from meridian.sync.ics_feed import IcsFeedError, fetch_ics_feed

router = APIRouter(tags=["import-export"])


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


def _app_secret(request: Request) -> str:
    secret: str = request.app.state.settings.app_secret
    return secret


def _ics_subscription_out(view: IcsSubscriptionView) -> IcsSubscriptionOut:
    return IcsSubscriptionOut(
        id=view.id,
        name=view.name,
        url=view.url,
        collection_id=view.collection_id,
        sync_interval_seconds=view.sync_interval_seconds,
        enabled=view.enabled,
        last_sync_at=view.last_sync_at,
        last_success_at=view.last_success_at,
        last_error=view.last_error,
        consecutive_failures=view.consecutive_failures,
        stopped=view.stopped,
    )


async def _resolve_ics_target(
    session: ApiSession,
    *,
    user_id: int,
    collection_id: int | None,
    create_collection_name: str | None,
) -> int:
    has_id = collection_id is not None
    has_name = create_collection_name is not None
    if has_id == has_name:
        raise InvalidPayloadError("必须且只能指定一个目标日历")
    collections = CollectionService()
    if has_name:
        name = (create_collection_name or "").strip()
        if not name:
            raise InvalidPayloadError("新日历名称不能为空")
        collection = await collections.create(
            session,
            user_id=user_id,
            collection_type=CollectionType.CALENDAR,
            name=name,
            supported_components=["VEVENT", "VTODO"],
        )
    else:
        collection = await collections.get_owned(session, user_id, collection_id or 0)
    if collection.type != CollectionType.CALENDAR:
        raise InvalidPayloadError("ICS 必须导入到日历集合")
    collections.assert_writable(collection)
    return collection.id


_ICS_EXPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "ICS 日历文件",
        "content": {
            "text/calendar": {
                "schema": {"type": "string", "format": "binary"},
            }
        },
    }
}
_VCF_EXPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "vCard 通讯录文件",
        "content": {
            "text/vcard": {
                "schema": {"type": "string", "format": "binary"},
            }
        },
    }
}


@router.post("/import", summary="导入 .ics / .vcf", response_model=ImportResultOut)
async def import_file(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    collection_id: int | None = Form(None),
    create_collection_name: str | None = Form(None),
    on_conflict: str = Form("skip", description="UID 冲突策略：skip / overwrite / duplicate"),
    file: UploadFile = File(...),
) -> ImportResultOut:
    raw = await file.read()
    if not raw:
        raise InvalidPayloadError("空文件")
    filename = file.filename or "upload.ics"
    if create_collection_name is not None:
        if collection_id is not None or filename.lower().endswith(".vcf"):
            raise InvalidPayloadError("只能为 ICS 文件创建新日历")
        target_collection_id = await _resolve_ics_target(
            session,
            user_id=user.id,
            collection_id=None,
            create_collection_name=create_collection_name,
        )
    elif collection_id is None:
        raise InvalidPayloadError("必须指定目标集合")
    else:
        target_collection_id = collection_id
    runtime: RuntimeSettings = request.state.runtime
    stats = await ImportExportService(runtime).import_bytes(
        session,
        user.id,
        collection_id=target_collection_id,
        payload=raw,
        filename=filename,
        on_conflict=on_conflict,
        meta=rest_write_meta(request, user, source="import"),
    )
    return ImportResultOut(
        collection_id=target_collection_id,
        created=stats.created,
        skipped=stats.skipped,
        overwritten=stats.overwritten,
        duplicated=stats.duplicated,
        failed=stats.failed,
        errors=list(stats.errors),
        truncated=False,
    )


@router.post(
    "/ics-import/import-url",
    summary="从 ICS URL 一次性导入",
    response_model=ImportResultOut,
)
async def import_ics_url(
    body: IcsImportUrlIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ImportResultOut:
    runtime = _runtime(request)
    collection_id = await _resolve_ics_target(
        session,
        user_id=user.id,
        collection_id=body.collection_id,
        create_collection_name=body.create_collection_name,
    )
    try:
        feed = await fetch_ics_feed(
            body.url,
            timeout_seconds=float(runtime.sync.request_timeout_seconds),
            max_bytes=runtime.sync.max_bytes_per_run,
        )
    except IcsFeedError as exc:
        raise InvalidPayloadError(str(exc)) from None
    if feed.not_modified:
        raise InvalidPayloadError("ICS 源未返回可导入的日历文件")
    stats = await ImportExportService(runtime).import_bytes(
        session,
        user.id,
        collection_id=collection_id,
        payload=feed.body,
        filename="remote.ics",
        on_conflict=body.on_conflict,
        meta=rest_write_meta(request, user, source="import"),
    )
    return ImportResultOut(
        collection_id=collection_id,
        created=stats.created,
        skipped=stats.skipped,
        overwritten=stats.overwritten,
        duplicated=stats.duplicated,
        failed=stats.failed,
        errors=list(stats.errors),
        truncated=False,
    )


@router.get(
    "/ics-import/subscriptions",
    summary="列出 ICS 订阅",
    response_model=IcsSubscriptionListOut,
)
async def list_ics_subscriptions(
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> IcsSubscriptionListOut:
    rows = await ExternalSourceService().list_ics_subscriptions(
        session,
        user_id=user.id,
        runtime=_runtime(request),
        app_secret=_app_secret(request),
    )
    return IcsSubscriptionListOut(items=[_ics_subscription_out(row) for row in rows])


@router.post(
    "/ics-import/subscriptions",
    summary="创建 ICS 周期订阅",
    response_model=IcsSubscriptionOut,
    status_code=201,
)
async def create_ics_subscription(
    body: IcsSubscriptionCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> IcsSubscriptionOut:
    collection_id = await _resolve_ics_target(
        session,
        user_id=user.id,
        collection_id=body.collection_id,
        create_collection_name=body.create_collection_name,
    )
    runtime = _runtime(request)
    view = await ExternalSourceService().create_ics_subscription(
        session,
        user_id=user.id,
        name=body.name,
        url=body.url,
        collection_id=collection_id,
        runtime=runtime,
        app_secret=_app_secret(request),
        sync_interval_seconds=body.sync_interval_seconds,
        conflict_policy=body.on_conflict,
    )
    await JobService().enqueue(
        session,
        "external_sync",
        payload={"source_id": view.id},
        trigger=JobTrigger.MANUAL,
        dedupe_key=f"external_sync:{view.id}",
        enqueued_by=f"user:{user.id}",
        actor_id=user.id,
    )
    return _ics_subscription_out(view)


@router.patch(
    "/ics-import/subscriptions/{source_id}",
    summary="更新 ICS 订阅",
    response_model=IcsSubscriptionOut,
)
async def patch_ics_subscription(
    source_id: int,
    body: IcsSubscriptionPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> IcsSubscriptionOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    view = await ExternalSourceService().update_ics_subscription(
        session,
        user_id=user.id,
        source_id=source_id,
        runtime=_runtime(request),
        app_secret=_app_secret(request),
        name=fields.get("name", UNSET),
        enabled=fields.get("enabled", UNSET),
        sync_interval_seconds=fields.get("sync_interval_seconds", UNSET),
    )
    return _ics_subscription_out(view)


@router.post(
    "/ics-import/subscriptions/{source_id}/sync",
    summary="手动同步 ICS 订阅",
    response_model=SyncEnqueueOut,
)
async def enqueue_ics_subscription_sync(
    source_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> SyncEnqueueOut:
    await ExternalSourceService().get_ics_subscription(
        session,
        user_id=user.id,
        source_id=source_id,
        runtime=_runtime(request),
        app_secret=_app_secret(request),
    )
    item = await JobService().enqueue(
        session,
        "external_sync",
        payload={"source_id": source_id, "force": True},
        trigger=JobTrigger.MANUAL,
        dedupe_key=f"external_sync:{source_id}:force",
        enqueued_by=f"user:{user.id}",
        actor_id=user.id,
    )
    return SyncEnqueueOut(queue_id=item.id, job_name=item.job_name, state=item.state)


@router.post(
    "/ics-import/subscriptions/{source_id}/unsubscribe",
    summary="退订 ICS 源",
    status_code=204,
)
async def unsubscribe_ics_subscription(
    source_id: int,
    body: IcsUnsubscribeIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    await ExternalSourceService().unsubscribe_ics(
        session,
        user_id=user.id,
        source_id=source_id,
        delete_events=body.delete_events,
        runtime=_runtime(request),
    )
    return Response(status_code=204)


@router.get(
    "/export/calendars/{collection_id}",
    summary="导出日历为 ICS",
    response_class=Response,
    responses=_ICS_EXPORT_RESPONSES,
)
async def export_calendar(
    collection_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    payload = await ImportExportService(runtime).export_calendar(
        session, user.id, collection_id, default_tzid=user.default_tzid
    )
    return Response(
        content=payload,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="calendar-{collection_id}.ics"'},
    )


@router.get(
    "/export/addressbooks/{collection_id}",
    summary="导出通讯录为 VCF",
    response_class=Response,
    responses=_VCF_EXPORT_RESPONSES,
)
async def export_addressbook(
    collection_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    payload = await ImportExportService(runtime).export_addressbook(session, user.id, collection_id)
    return Response(
        content=payload,
        media_type="text/vcard",
        headers={"Content-Disposition": f'attachment; filename="contacts-{collection_id}.vcf"'},
    )
