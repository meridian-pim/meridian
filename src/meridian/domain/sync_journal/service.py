"""sync-token 编解码与 collection_changes 追加。"""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidSyncTokenError
from meridian.db.models.collection import DavCollection
from meridian.db.models.sync import CollectionChange

TOKEN_PREFIX = "http://meridian.local/ns/sync"  # noqa: S105


class SyncJournalService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    def encode(self, collection_id: int, seq: int) -> str:
        return f"{TOKEN_PREFIX}/{collection_id}/{seq}"

    def decode(self, token: str, collection: DavCollection) -> int:
        prefix = f"{TOKEN_PREFIX}/{collection.id}/"
        if not token.startswith(prefix):
            raise InvalidSyncTokenError("sync-token 无效", token=token)
        rest = token.removeprefix(prefix)
        try:
            seq = int(rest)
        except ValueError:
            raise InvalidSyncTokenError("sync-token 无效", token=token) from None
        if seq < collection.min_valid_seq:
            raise InvalidSyncTokenError(
                "sync-token 已过期", token=token, min_valid_seq=collection.min_valid_seq
            )
        return seq

    async def append(
        self,
        session: AsyncSession,
        *,
        collection_id: int,
        resource_id: int | None,
        href: str,
        change_type: str,
        etag: str | None,
    ) -> int:
        stmt = (
            update(DavCollection)
            .where(DavCollection.id == collection_id)
            .values(sync_seq=DavCollection.sync_seq + 1, updated_at=self._clock.now())
            .returning(DavCollection.sync_seq)
        )
        seq = await session.scalar(stmt)
        if seq is None:
            msg = "递增 sync_seq 失败"
            raise RuntimeError(msg)
        session.add(
            CollectionChange(
                collection_id=collection_id,
                seq=seq,
                resource_id=resource_id,
                href=href,
                change_type=change_type,
                etag=etag,
                changed_at=self._clock.now(),
            )
        )
        await session.flush()
        return seq
