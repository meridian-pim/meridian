"""账号级待办排序预设。

事务边界：调用方持有 session。写方法只 flush，不 commit。
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.db.models.task_sort_preset import TaskSortPreset
from meridian.domain.task_sort_presets.repository import TaskSortPresetRepository
from meridian.domain.task_sort_presets.schemas import validate_keys

UNSET = object()


class TaskSortPresetService:
    def __init__(self) -> None:
        self._repo = TaskSortPresetRepository()

    async def get(self, session: AsyncSession, user_id: int, preset_id: int) -> TaskSortPreset:
        """按 id 读取当前用户的预设。跨用户当不存在。只查询。"""
        row = await self._repo.get(session, preset_id)
        if row is None or row.user_id != user_id:
            raise NotFoundError("排序预设不存在", preset_id=preset_id)
        return row

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[TaskSortPreset]:
        """当前用户全部预设。只查询。"""
        return await self._repo.list_for_user(session, user_id)

    async def get_default_for_user(
        self, session: AsyncSession, user_id: int
    ) -> TaskSortPreset | None:
        """账号默认预设。没有则 None。只查询。"""
        return await self._repo.get_default_for_user(session, user_id)

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        name: str,
        keys: object,
        is_default: bool = False,
    ) -> TaskSortPreset:
        """新建预设。只 flush，不 commit。"""
        stripped = _require_name(name)
        parsed = validate_keys(keys)
        if is_default:
            await self._repo.clear_defaults(session, user_id)
            await session.flush()
        row = TaskSortPreset(
            user_id=user_id,
            name=stripped,
            keys=[{"field": item["field"], "dir": item["dir"]} for item in parsed],
            is_default=is_default,
        )
        try:
            await self._repo.add(session, row)
        except IntegrityError as exc:
            raise ConflictError("排序预设名称已存在", name=stripped) from exc
        return row

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        preset_id: int,
        *,
        name: str | object = UNSET,
        keys: object = UNSET,
        is_default: bool | object = UNSET,
    ) -> TaskSortPreset:
        """部分更新。只 flush，不 commit。"""
        row = await self.get(session, user_id, preset_id)
        if name is UNSET and keys is UNSET and is_default is UNSET:
            raise InvalidPayloadError("没有可更新的字段")
        if name is not UNSET:
            row.name = _require_name(str(name))
        if keys is not UNSET:
            row.keys = [
                {"field": item["field"], "dir": item["dir"]} for item in validate_keys(keys)
            ]
        if is_default is True:
            await self._repo.clear_defaults(session, user_id)
            await session.flush()
            session.expire(row, ["is_default"])
            row.is_default = True
        elif is_default is False:
            row.is_default = False
        row.updated_at = get_clock().now()
        try:
            await session.flush()
        except IntegrityError as exc:
            raise ConflictError("排序预设名称已存在", name=row.name) from exc
        return row

    async def set_default(
        self, session: AsyncSession, user_id: int, preset_id: int
    ) -> TaskSortPreset:
        """把该预设标为默认，同用户其它行取消。只 flush。"""
        return await self.update(session, user_id, preset_id, is_default=True)

    async def delete(self, session: AsyncSession, user_id: int, preset_id: int) -> None:
        """硬删。删默认预设不自动另选。只 flush，不 commit。"""
        row = await self.get(session, user_id, preset_id)
        await self._repo.delete(session, row)


def _require_name(name: str) -> str:
    stripped = name.strip()
    if not stripped:
        raise InvalidPayloadError("名称不能为空")
    return stripped
