"""导入导出 REST。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas.misc import ImportResultOut
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.imex.service import ImportExportService

router = APIRouter(tags=["import-export"])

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
    collection_id: int = Form(...),
    on_conflict: str = Form("skip", description="UID 冲突策略：skip / overwrite / duplicate"),
    file: UploadFile = File(...),
) -> ImportResultOut:
    raw = await file.read()
    if not raw:
        raise InvalidPayloadError("空文件")
    filename = file.filename or "upload.ics"
    runtime: RuntimeSettings = request.state.runtime
    stats = await ImportExportService(runtime).import_bytes(
        session,
        user.id,
        collection_id=collection_id,
        payload=raw,
        filename=filename,
        on_conflict=on_conflict,
        meta=rest_write_meta(request, user, source="import"),
    )
    return ImportResultOut(
        created=stats.created,
        skipped=stats.skipped,
        overwritten=stats.overwritten,
        duplicated=stats.duplicated,
        failed=stats.failed,
        errors=list(stats.errors),
    )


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
