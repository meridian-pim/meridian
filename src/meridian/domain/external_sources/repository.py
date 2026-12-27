"""外部源仓储。软删除的源不出现在 list 结果里。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.external import ExternalCollection, ExternalSource
from meridian.db.models.user import User


def _sync_sources() -> Select[tuple[ExternalSource]]:
    """调度和执行都排除已停用或软删除的账号，手动同步也受此限制。"""
    return (
        select(ExternalSource)
        .join(User, User.id == ExternalSource.user_id)
        .where(
            ExternalSource.deleted_at.is_(None),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )


class ExternalSourceRepository:
    async def get_for_sync(self, session: AsyncSession, source_id: int) -> ExternalSource | None:
        """任务执行时重新核对账号，覆盖停用前已入队的任务。"""
        stmt = _sync_sources().where(ExternalSource.id == source_id)
        return cast(ExternalSource | None, await session.scalar(stmt))

    async def lock_active_owner(self, session: AsyncSession, source_id: int) -> bool:
        """本地批次提交前防止账号状态并发变更，远端请求期间不加锁。"""
        stmt = (
            _sync_sources()
            .with_only_columns(User.id)
            .where(ExternalSource.id == source_id)
            .with_for_update(read=True, of=User)
        )
        return await session.scalar(stmt) is not None

    async def get(self, session: AsyncSession, source_id: int) -> ExternalSource | None:
        return await session.get(ExternalSource, source_id)

    async def get_for_update(self, session: AsyncSession, source_id: int) -> ExternalSource | None:
        stmt = select(ExternalSource).where(ExternalSource.id == source_id).with_for_update()
        return cast(ExternalSource | None, await session.scalar(stmt))

    async def list_for_user(
        self, session: AsyncSession, user_id: int, *, kind: str | None = None
    ) -> list[ExternalSource]:
        stmt = (
            select(ExternalSource)
            .where(ExternalSource.user_id == user_id, ExternalSource.deleted_at.is_(None))
            .order_by(ExternalSource.id)
        )
        if kind is not None:
            stmt = stmt.where(ExternalSource.kind == kind)
        return list((await session.scalars(stmt)).all())

    async def list_enabled(
        self, session: AsyncSession, *, kind: str | None = None
    ) -> list[ExternalSource]:
        stmt = _sync_sources().where(ExternalSource.enabled.is_(True)).order_by(ExternalSource.id)
        if kind is not None:
            stmt = stmt.where(ExternalSource.kind == kind)
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, source: ExternalSource) -> ExternalSource:
        session.add(source)
        await session.flush()
        return source

    async def list_collections(
        self, session: AsyncSession, source_id: int
    ) -> list[ExternalCollection]:
        stmt = (
            select(ExternalCollection)
            .where(ExternalCollection.source_id == source_id)
            .order_by(ExternalCollection.id)
        )
        return list((await session.scalars(stmt)).all())

    async def get_collection(
        self, session: AsyncSession, collection_id: int
    ) -> ExternalCollection | None:
        return await session.get(ExternalCollection, collection_id)

    async def get_collection_for_update(
        self, session: AsyncSession, collection_id: int
    ) -> ExternalCollection | None:
        stmt = (
            select(ExternalCollection)
            .where(ExternalCollection.id == collection_id)
            .with_for_update()
        )
        return cast(ExternalCollection | None, await session.scalar(stmt))

    async def add_collection(
        self, session: AsyncSession, collection: ExternalCollection
    ) -> ExternalCollection:
        session.add(collection)
        await session.flush()
        return collection
