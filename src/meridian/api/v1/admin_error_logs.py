"""管理端进程错误日志列表。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from fastapi import APIRouter, Query

from meridian.api.deps import ApiAdmin, ApiSession
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.error_logs import ErrorLogLevel, ErrorLogOut, ErrorLogSource
from meridian.core.errors import InvalidPayloadError
from meridian.domain.error_log.service import ErrorLogService

router = APIRouter(prefix="/admin/error-logs", tags=["admin-error-logs"])


def _time_id_cursor(cursor: str | None) -> tuple[datetime, int] | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_created = payload.get("created_at")
    raw_id = payload.get("id")
    if not isinstance(raw_created, str) or not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise InvalidPayloadError("非法 cursor")
    try:
        created_at = datetime.fromisoformat(raw_created)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return created_at, raw_id


def _split_page[T](rows: list[T], limit: int) -> tuple[list[T], bool]:
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False


def _error_log_out(row: Any) -> ErrorLogOut:
    return ErrorLogOut(
        id=row.id,
        created_at=row.created_at,
        level=cast(ErrorLogLevel, row.level),
        logger_name=row.logger_name,
        event=row.event,
        message=row.message,
        source=cast(ErrorLogSource, row.source),
        plugin_id=row.plugin_id,
        request_id=row.request_id,
        job_name=row.job_name,
        run_id=row.run_id,
        fields=dict(row.fields or {}),
    )


@router.get("", summary="进程错误日志", response_model=PageOut[ErrorLogOut])
async def admin_list_error_logs(
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    level: ErrorLogLevel | None = Query(default=None),
    source: ErrorLogSource | None = Query(default=None),
    plugin_id: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    q: str | None = Query(default=None),
) -> PageOut[ErrorLogOut]:
    del user
    if since is not None and until is not None and until <= since:
        raise InvalidPayloadError("until 必须晚于 since")
    page_size = clamp_limit(limit)
    rows = await ErrorLogService().list_page(
        session,
        before=_time_id_cursor(cursor),
        limit=page_size + 1,
        level=level,
        source=source,
        plugin_id=plugin_id,
        since=since,
        until=until,
        q=q,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor({"created_at": last.created_at.isoformat(), "id": last.id})
    return PageOut(items=[_error_log_out(item) for item in page], next_cursor=next_cursor)
