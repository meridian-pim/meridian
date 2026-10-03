"""工时记录 REST。sidecar，不用 If-Match。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Query

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.time_records import (
    TimeRecordCreateIn,
    TimeRecordOut,
    TimeRecordPatchIn,
    TimeRecordSummaryOut,
)
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.time_record import TimeRecord
from meridian.domain.time_records.service import UNSET, TimeRecordService

router = APIRouter(prefix="/time-records", tags=["time-records"])


def _component(value: str | None) -> Literal["VEVENT", "VTODO"] | None:
    if value == "VEVENT":
        return "VEVENT"
    if value == "VTODO":
        return "VTODO"
    return None


def _polarity(value: str | None) -> Literal["longer", "shorter"] | None:
    if value == "longer":
        return "longer"
    if value == "shorter":
        return "shorter"
    return None


def _out(row: TimeRecord) -> TimeRecordOut:
    return TimeRecordOut(
        id=row.id,
        description=row.description,
        started_at=row.started_at,
        ended_at=row.ended_at,
        linked_resource_id=row.linked_resource_id,
        linked_component_type=_component(row.linked_component_type),
        linked_summary=row.linked_summary,
        planned_end_at=row.planned_end_at,
        goal_polarity=_polarity(row.goal_polarity),
        target_ended_at=row.target_ended_at,
        reminded_at=row.reminded_at,
        overrun_reminded_at=row.overrun_reminded_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _cursor_mark(payload: dict[str, Any] | None) -> tuple[datetime, int] | None:
    if payload is None:
        return None
    try:
        return datetime.fromisoformat(str(payload["started_at"])), int(payload["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc


@router.get("", summary="列出工时记录", response_model=PageOut[TimeRecordOut])
async def list_time_records(
    session: ApiSession,
    user: ApiUser,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    linked_resource_id: int | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[TimeRecordOut]:
    page_size = clamp_limit(limit)
    mark = _cursor_mark(decode_cursor(cursor))
    rows = await TimeRecordService().list_page(
        session,
        user.id,
        start=start,
        end=end,
        linked_resource_id=linked_resource_id,
        before_started_at=mark[0] if mark else None,
        before_id=mark[1] if mark else None,
        limit=page_size + 1,
    )
    extra = rows[: page_size + 1]
    page = extra[:page_size]
    next_cursor = None
    if len(extra) > page_size and page:
        last = page[-1]
        next_cursor = encode_cursor({"started_at": last.started_at.isoformat(), "id": last.id})
    return PageOut(items=[_out(row) for row in page], next_cursor=next_cursor)


@router.get("/running", summary="正在计时的记录", response_model=list[TimeRecordOut])
async def list_running_time_records(session: ApiSession, user: ApiUser) -> list[TimeRecordOut]:
    rows = await TimeRecordService().list_running(session, user.id)
    return [_out(row) for row in rows]


@router.get("/summary", summary="窗口内聚合", response_model=TimeRecordSummaryOut)
async def summarize_time_records(
    session: ApiSession,
    user: ApiUser,
    start: datetime = Query(...),
    end: datetime = Query(...),
) -> TimeRecordSummaryOut:
    payload = await TimeRecordService().summarize(session, user.id, start=start, end=end)
    return TimeRecordSummaryOut.model_validate(payload)


@router.post("", status_code=201, summary="新建工时记录", response_model=TimeRecordOut)
async def create_time_record(
    body: TimeRecordCreateIn,
    session: ApiSession,
    user: ApiUser,
) -> TimeRecordOut:
    row = await TimeRecordService().create(
        session,
        user.id,
        description=body.description,
        started_at=body.started_at,
        ended_at=body.ended_at,
        linked_resource_id=body.linked_resource_id,
        goal_polarity=body.goal_polarity,
        target_ended_at=body.target_ended_at,
        target_duration_ms=body.target_duration_ms,
    )
    return _out(row)


@router.get("/{record_id}", summary="工时记录详情", response_model=TimeRecordOut)
async def get_time_record(record_id: int, session: ApiSession, user: ApiUser) -> TimeRecordOut:
    return _out(await TimeRecordService().get(session, user.id, record_id))


@router.patch("/{record_id}", summary="更新工时记录", response_model=TimeRecordOut)
async def patch_time_record(
    record_id: int,
    body: TimeRecordPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> TimeRecordOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    row = await TimeRecordService().update(
        session,
        user.id,
        record_id,
        description=fields.get("description", UNSET),
        started_at=fields.get("started_at", UNSET),
        ended_at=fields.get("ended_at", UNSET),
        linked_resource_id=fields.get("linked_resource_id", UNSET),
        goal_polarity=fields.get("goal_polarity", UNSET),
        target_ended_at=fields.get("target_ended_at", UNSET),
        target_duration_ms=fields.get("target_duration_ms", UNSET),
        reminded_at=fields.get("reminded_at", UNSET),
        overrun_reminded_at=fields.get("overrun_reminded_at", UNSET),
    )
    return _out(row)


@router.delete("/{record_id}", status_code=204, summary="删除工时记录")
async def delete_time_record(record_id: int, session: ApiSession, user: ApiUser) -> None:
    await TimeRecordService().delete(session, user.id, record_id)
