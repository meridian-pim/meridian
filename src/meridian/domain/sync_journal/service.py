"""sync-token 编解码与 collection_changes 追加。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidSyncTokenError
from meridian.db.models.collection import DavCollection
from meridian.db.models.sync import CollectionChange

TOKEN_PREFIX = "http://meridian.local/ns/sync"  # noqa: S105


@dataclass(frozen=True, slots=True)
class SyncChange:
    seq: int
    resource_id: int | None
    href: str
    change_type: str
    etag: str | None


class SyncJournalService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    def encode(
        self,
        collection_id: int,
        seq: int,
        *,
        after_href: str | None = None,
        overlay_rev: int | None = None,
    ) -> str:
        token = f"{TOKEN_PREFIX}/{collection_id}/{seq}"
        if overlay_rev is not None:
            token = f"{token}/o/{overlay_rev}"
        if after_href:
            return f"{token}/after/{after_href}"
        return token

    def decode(self, token: str, collection: DavCollection) -> int:
        seq, _after = self.decode_parts(token, collection)
        return seq

    def decode_parts(self, token: str, collection: DavCollection) -> tuple[int, str | None]:
        seq, after_href, _overlay_rev = self.decode_overlay_parts(token, collection)
        return seq, after_href

    def decode_overlay_parts(
        self, token: str, collection: DavCollection
    ) -> tuple[int, str | None, int | None]:
        """解析 seq、可选 after_href、可选 overlay_rev。

        覆盖后 token 形如 ``{prefix}/{collection_id}/{seq}/o/{overlay_rev}``。
        ``/o/{rev}`` 不参与 journal 回放，只用于 token 相等比较。
        """
        prefix = f"{TOKEN_PREFIX}/{collection.id}/"
        if not token.startswith(prefix):
            raise InvalidSyncTokenError("sync-token 无效", token=token)
        rest = token.removeprefix(prefix)
        after_href: str | None = None
        seq_text, separator, after_raw = rest.partition("/after/")
        if separator:
            if not after_raw:
                raise InvalidSyncTokenError("sync-token 无效", token=token)
            after_href = after_raw
        overlay_rev: int | None = None
        seq_part, overlay_sep, overlay_raw = seq_text.partition("/o/")
        if overlay_sep:
            if not overlay_raw or "/" in overlay_raw:
                raise InvalidSyncTokenError("sync-token 无效", token=token)
            try:
                overlay_rev = int(overlay_raw)
            except ValueError:
                raise InvalidSyncTokenError("sync-token 无效", token=token) from None
            if overlay_rev < 0:
                raise InvalidSyncTokenError("sync-token 无效", token=token)
            seq_text = seq_part
        try:
            seq = int(seq_text)
        except ValueError:
            raise InvalidSyncTokenError("sync-token 无效", token=token) from None
        if seq < collection.min_valid_seq:
            raise InvalidSyncTokenError(
                "sync-token 已过期", token=token, min_valid_seq=collection.min_valid_seq
            )
        return seq, after_href, overlay_rev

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
        return seq

    async def list_since(
        self, session: AsyncSession, collection_id: int, after_seq: int
    ) -> list[SyncChange]:
        """返回 seq > after_seq 的变更，按 seq ASC。

        有 limit 时由调用方按 href 折叠（不可 SQL LIMIT / DISTINCT ON）。
        无 limit 时调用方折叠结果等价于 DISTINCT ON (href) ORDER BY href, seq DESC。
        """
        stmt = (
            select(CollectionChange)
            .where(
                CollectionChange.collection_id == collection_id,
                CollectionChange.seq > after_seq,
            )
            .order_by(CollectionChange.seq.asc())
        )
        rows = list((await session.scalars(stmt)).all())
        return [
            SyncChange(
                seq=row.seq,
                resource_id=row.resource_id,
                href=row.href,
                change_type=row.change_type,
                etag=row.etag,
            )
            for row in rows
        ]
