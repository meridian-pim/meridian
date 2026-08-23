"""待办排序预设 REST。"""

from __future__ import annotations

from fastapi import APIRouter

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.task_sort_presets import (
    TaskSortKeyIn,
    TaskSortPresetCreateIn,
    TaskSortPresetOut,
    TaskSortPresetPatchIn,
)
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.task_sort_preset import TaskSortPreset
from meridian.domain.task_sort_presets.service import UNSET, TaskSortPresetService

router = APIRouter(prefix="/task-sort-presets", tags=["task-sort-presets"])


def _out(row: TaskSortPreset) -> TaskSortPresetOut:
    return TaskSortPresetOut(
        id=row.id,
        name=row.name,
        keys=[TaskSortKeyIn.model_validate(item) for item in row.keys],
        is_default=row.is_default,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", summary="列出排序预设", response_model=PageOut[TaskSortPresetOut])
async def list_task_sort_presets(session: ApiSession, user: ApiUser) -> PageOut[TaskSortPresetOut]:
    rows = await TaskSortPresetService().list_for_user(session, user.id)
    return PageOut(items=[_out(row) for row in rows], next_cursor=None)


@router.post("", status_code=201, summary="新建排序预设", response_model=TaskSortPresetOut)
async def create_task_sort_preset(
    body: TaskSortPresetCreateIn,
    session: ApiSession,
    user: ApiUser,
) -> TaskSortPresetOut:
    row = await TaskSortPresetService().create(
        session,
        user.id,
        name=body.name,
        keys=[item.model_dump() for item in body.keys],
        is_default=body.is_default,
    )
    return _out(row)


@router.get("/{preset_id}", summary="排序预设详情", response_model=TaskSortPresetOut)
async def get_task_sort_preset(
    preset_id: int, session: ApiSession, user: ApiUser
) -> TaskSortPresetOut:
    return _out(await TaskSortPresetService().get(session, user.id, preset_id))


@router.patch("/{preset_id}", summary="更新排序预设", response_model=TaskSortPresetOut)
async def patch_task_sort_preset(
    preset_id: int,
    body: TaskSortPresetPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> TaskSortPresetOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    row = await TaskSortPresetService().update(
        session,
        user.id,
        preset_id,
        name=fields.get("name", UNSET),
        keys=fields.get("keys", UNSET),
        is_default=fields.get("is_default", UNSET),
    )
    return _out(row)


@router.delete("/{preset_id}", status_code=204, summary="删除排序预设")
async def delete_task_sort_preset(preset_id: int, session: ApiSession, user: ApiUser) -> None:
    await TaskSortPresetService().delete(session, user.id, preset_id)
