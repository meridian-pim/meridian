"""Import / export 走统一写入管线。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：每条成功导入都经 ResourceService.put（历史、投影、同步日志）。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.core.ids import new_rest_href, new_uid
from meridian.db.models.resource import DavResource
from meridian.db.types import CollectionType, ComponentType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.imex.split import split_ics, split_vcf
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, parse_tree
from meridian.formats.vcard.serialize import serialize as serialize_vcard
from meridian.formats.vcard.structure import parse_card


@dataclass(frozen=True, slots=True)
class ImportStats:
    created: int
    skipped: int
    overwritten: int
    duplicated: int
    failed: int
    errors: tuple[str, ...]


class ImportExportService:
    def __init__(self, runtime: RuntimeSettings) -> None:
        self._runtime = runtime
        self._collections = CollectionService()
        self._resources = ResourceService(runtime)
        self._repo = ResourceRepository()
        self._overlay = OverlayService()

    async def import_bytes(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        payload: bytes,
        filename: str,
        on_conflict: str,
        meta: WriteMeta,
    ) -> ImportStats:
        """导入 .ics / .vcf。on_conflict: skip / overwrite / duplicate。只 flush。"""
        if on_conflict not in {"skip", "overwrite", "duplicate"}:
            raise InvalidPayloadError("非法 UID 冲突策略", on_conflict=on_conflict)
        collection = await self._collections.get_owned(session, user_id, collection_id)
        self._collections.assert_writable(collection)
        name = filename.lower()
        if name.endswith(".ics") or (
            not name.endswith(".vcf") and collection.type == CollectionType.CALENDAR
        ):
            if collection.type != CollectionType.CALENDAR:
                raise InvalidPayloadError("ICS 只能导入日历集合")
            pieces = split_ics(payload)
            addressbook = False
        elif name.endswith(".vcf") or collection.type == CollectionType.ADDRESSBOOK:
            if collection.type != CollectionType.ADDRESSBOOK:
                raise InvalidPayloadError("VCF 只能导入通讯录集合")
            pieces = split_vcf(payload)
            addressbook = True
        else:
            raise InvalidPayloadError("仅支持 .ics / .vcf")

        created = skipped = overwritten = duplicated = failed = 0
        errors: list[str] = []
        for uid, body in pieces:
            existing = await self._repo.get_live_by_uid(session, collection.id, uid)
            if existing is not None and on_conflict == "skip":
                skipped += 1
                continue
            stored = body
            href = existing.href if existing is not None else new_rest_href(addressbook=addressbook)
            outcome = "created" if existing is None else "overwritten"
            if existing is not None and on_conflict == "duplicate":
                stored = _retarget_uid(body, addressbook=addressbook)
                href = new_rest_href(addressbook=addressbook)
                outcome = "duplicated"
            try:
                await self._resources.put(
                    session,
                    collection_id=collection.id,
                    href=href,
                    raw_data=stored,
                    meta=meta,
                )
            except Exception as exc:
                failed += 1
                errors.append(f"{uid}: {exc}")
                continue
            if outcome == "created":
                created += 1
            elif outcome == "overwritten":
                overwritten += 1
            else:
                duplicated += 1
        return ImportStats(
            created=created,
            skipped=skipped,
            overwritten=overwritten,
            duplicated=duplicated,
            failed=failed,
            errors=tuple(errors),
        )

    async def export_calendar(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        *,
        default_tzid: str | None = None,
    ) -> bytes:
        """拼接集合内全部存活 ICS。只查询。不推 sync_seq。

        本地日历仍拼接 ``raw_data``。只读日历（``source_type != local``）与未展开
        CalDAV GET 同一策略：每条存活 VEVENT/VTODO 走 ``OverlayService.synthesize_raw``，
        overlay-add 走 ``synthesize_add``。hide 不写 ``STATUS:CANCELLED``，隐藏系列仍导出。
        """
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if collection.type != CollectionType.CALENDAR:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        live = await self._repo.list_live(session, collection_id)
        calendar_rows = [row for row in live if row.component_type != ComponentType.VCARD]
        if str(collection.source_type) == SourceType.LOCAL:
            return _join_ics([row.raw_data.encode() for row in calendar_rows])
        tzid = default_tzid or self._runtime.users.default_tzid
        return await self._export_readonly_calendar(
            session, user_id, collection.id, calendar_rows, default_tzid=tzid
        )

    async def _export_readonly_calendar(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        live: list[DavResource],
        *,
        default_tzid: str,
    ) -> bytes:
        chunks: list[bytes] = []
        live_uids: set[str] = set()
        for row in live:
            if row.component_type not in {ComponentType.VEVENT, ComponentType.VTODO}:
                chunks.append(row.raw_data.encode())
                continue
            uid = str(row.uid or "")
            live_uids.add(uid)
            synthesized, _rev = await self._overlay.synthesize_raw(
                session,
                user_id,
                collection_id,
                uid,
                row.raw_data,
                default_tzid=default_tzid,
            )
            chunks.append(synthesized.encode("utf-8"))
        adds = await self._overlay.list_adds_for_collection(session, user_id, collection_id)
        for add_row in adds:
            if add_row.uid in live_uids:
                continue
            synthesized, _rev = await self._overlay.synthesize_add(
                session, user_id, add_row, default_tzid=default_tzid
            )
            chunks.append(synthesized.encode("utf-8"))
        return _join_ics(chunks)

    async def export_addressbook(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> bytes:
        """拼接集合内全部存活 VCF。只查询。"""
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if collection.type != CollectionType.ADDRESSBOOK:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        live = await self._repo.list_live(session, collection_id)
        parts = [row.raw_data.strip() for row in live]
        text = "\r\n".join(parts)
        if text and not text.endswith("\r\n"):
            text += "\r\n"
        return text.encode()


def _retarget_uid(raw: bytes, *, addressbook: bool) -> bytes:
    uid = new_uid()
    if addressbook:
        card = parse_card(raw)
        card.replace("UID", uid)
        return serialize_vcard(card)
    parsed = parse_ical(raw)
    parsed.master.replace("UID", uid)
    for override in parsed.overrides:
        override.replace("UID", uid)
    return serialize(parsed.tree)


def _join_ics(chunks: list[bytes]) -> bytes:
    if not chunks:
        return (
            b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Meridian//Export//EN\r\nEND:VCALENDAR\r\n"
        )
    if len(chunks) == 1:
        return chunks[0]
    first = parse_tree(chunks[0])
    extras: list[CalComponent] = []
    for chunk in chunks[1:]:
        extras.extend(parse_tree(chunk).components)
    merged = CalComponent(
        name=first.name,
        props=list(first.props),
        components=[*first.components, *extras],
    )
    return serialize(merged)
