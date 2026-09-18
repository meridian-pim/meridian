"""task_sort_presets 仓储。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.task_sort_preset import TaskSortPreset


class TaskSortPresetRepository:
    async def get(self, session: AsyncSession, preset_id: int) -> TaskSortPreset | None:
        return await session.get(TaskSortPreset, preset_id)

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[TaskSortPreset]:
        stmt = (
            select(TaskSortPreset)
            .where(TaskSortPreset.user_id == user_id)
            .order_by(TaskSortPreset.id.asc())
        )
        return list((await session.scalars(stmt)).all())

    async def get_default_for_user(
        self, session: AsyncSession, user_id: int
    ) -> TaskSortPreset | None:
        stmt = select(TaskSortPreset).where(
            TaskSortPreset.user_id == user_id,
            TaskSortPreset.is_default.is_(True),
        )
        return cast(TaskSortPreset | None, await session.scalar(stmt))

    async def add(self, session: AsyncSession, row: TaskSortPreset) -> TaskSortPreset:
        session.add(row)
        await session.flush()
        return row

    async def delete(self, session: AsyncSession, row: TaskSortPreset) -> None:
        await session.delete(row)
        await session.flush()

    async def clear_defaults(self, session: AsyncSession, user_id: int) -> None:
        await session.execute(
            update(TaskSortPreset)
            .where(TaskSortPreset.user_id == user_id, TaskSortPreset.is_default.is_(True))
            .values(is_default=False)
        )
