"""一次性 CalDAV 导入 REST：发现远端日历并写入本地可写集合。

凭据只在请求体，不落库。不走 external-sources / jobs。
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas.dav_import import (
    DavImportCalendarOut,
    DavImportDiscoverIn,
    DavImportDiscoverOut,
    DavImportIn,
    DavImportResultOut,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.dav_import.service import DavImportService

router = APIRouter(prefix="/dav-import", tags=["dav-import"])


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


@router.post("/discover", summary="发现远端 CalDAV 日历", response_model=DavImportDiscoverOut)
async def discover_remote(
    body: DavImportDiscoverIn,
    request: Request,
    user: ApiUser,
) -> DavImportDiscoverOut:
    del user  # 鉴权由依赖完成；发现不读本地库
    calendars = await DavImportService(_runtime(request)).discover(
        base_url=body.base_url,
        username=body.username,
        password=body.password,
    )
    return DavImportDiscoverOut(
        calendars=[
            DavImportCalendarOut(
                href=item.href,
                display_name=item.display_name,
                components=list(item.components),
            )
            for item in calendars
        ]
    )


@router.post("/import", summary="一次性导入远端日历到本地", response_model=DavImportResultOut)
async def import_remote(
    body: DavImportIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> DavImportResultOut:
    result = await DavImportService(_runtime(request)).import_remote(
        session,
        user.id,
        base_url=body.base_url,
        username=body.username,
        password=body.password,
        remote_href=body.remote_href,
        on_conflict=body.on_conflict,
        collection_id=body.collection_id,
        create_collection_name=body.create_collection_name,
        meta=rest_write_meta(request, user, source="import"),
    )
    return DavImportResultOut(
        collection_id=result.collection_id,
        created=result.created,
        skipped=result.skipped,
        overwritten=result.overwritten,
        duplicated=result.duplicated,
        failed=result.failed,
        errors=list(result.errors),
        truncated=result.truncated,
    )
