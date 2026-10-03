"""一次性 CalDAV → 本地可写日历导入。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：可能新建本地日历；每条成功导入经 ResourceService.put（source=import）。
凭据仅作 HTTP 认证，不落库、不记日志。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError
from meridian.core.logging import get_logger
from meridian.db.types import CollectionType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.dav_import.fetch import fetch_calendar_bodies, list_calendar_members
from meridian.domain.imex.service import ImportExportService
from meridian.domain.resources.schemas import WriteMeta
from meridian.sync.client import CalDavClient
from meridian.sync.discovery import RemoteCalendar, discover_calendars

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DavImportResult:
    collection_id: int
    created: int
    skipped: int
    overwritten: int
    duplicated: int
    failed: int
    errors: tuple[str, ...]
    truncated: bool


class DavImportService:
    def __init__(self, runtime: RuntimeSettings) -> None:
        self._runtime = runtime
        self._collections = CollectionService()
        self._imex = ImportExportService(runtime)

    async def discover(
        self,
        *,
        base_url: str,
        username: str | None,
        password: str | None,
    ) -> tuple[RemoteCalendar, ...]:
        """发现远端日历。``DavAuthError`` / ``DavClientError`` 向上抛出。"""
        timeout = float(self._runtime.sync.request_timeout_seconds)
        async with CalDavClient(
            base_url=base_url,
            username=username,
            password=password,
            timeout_seconds=timeout,
        ) as client:
            calendars = await discover_calendars(client, base_url)
        log.info("meridian.dav_import.discover", calendars=len(calendars))
        return calendars

    async def import_remote(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        base_url: str,
        username: str | None,
        password: str | None,
        remote_href: str,
        on_conflict: str,
        meta: WriteMeta,
        collection_id: int | None = None,
        create_collection_name: str | None = None,
    ) -> DavImportResult:
        """从远端日历一次性导入到本地可写集合。只 flush。"""
        if on_conflict not in {"skip", "overwrite", "duplicate"}:
            raise InvalidPayloadError("非法 UID 冲突策略", on_conflict=on_conflict)
        target_id = await self._resolve_target(
            session,
            user_id,
            collection_id=collection_id,
            create_collection_name=create_collection_name,
        )

        sync_cfg = self._runtime.sync
        timeout = float(sync_cfg.request_timeout_seconds)
        max_resources = sync_cfg.max_resources_per_run
        max_bytes = sync_cfg.max_bytes_per_run
        batch_size = sync_cfg.multiget_batch_size

        created = skipped = overwritten = duplicated = failed = 0
        errors: list[str] = []
        truncated = False
        bytes_fetched = 0
        processed = 0

        async with CalDavClient(
            base_url=base_url,
            username=username,
            password=password,
            timeout_seconds=timeout,
        ) as client:
            # 仅列举到上限 +1，用来判断是否还有未处理成员。
            members = await list_calendar_members(
                client,
                remote_href,
                max_members=max_resources + 1,
            )
            to_import = members[:max_resources]
            if len(members) > max_resources:
                truncated = True

            need_fetch = [m.href for m in to_import if m.body is None]
            bodies = await fetch_calendar_bodies(
                client,
                remote_href,
                need_fetch,
                batch_size=batch_size,
            )

            for member in to_import:
                body = member.body if member.body is not None else bodies.get(member.href)
                if body is None:
                    failed += 1
                    errors.append(f"{member.href}: 无法拉取日历数据")
                    processed += 1
                    continue
                if bytes_fetched + len(body) > max_bytes:
                    truncated = True
                    break
                bytes_fetched += len(body)
                try:
                    stats = await self._imex.import_bytes(
                        session,
                        user_id,
                        collection_id=target_id,
                        payload=body,
                        filename="import.ics",
                        on_conflict=on_conflict,
                        meta=meta,
                    )
                except Exception as exc:
                    failed += 1
                    errors.append(f"{member.href}: {exc}")
                    processed += 1
                    continue
                created += stats.created
                skipped += stats.skipped
                overwritten += stats.overwritten
                duplicated += stats.duplicated
                failed += stats.failed
                errors.extend(stats.errors)
                processed += 1

        log.info(
            "meridian.dav_import.done",
            collection_id=target_id,
            processed=processed,
            truncated=truncated,
            created=created,
            skipped=skipped,
            overwritten=overwritten,
            duplicated=duplicated,
            failed=failed,
        )
        return DavImportResult(
            collection_id=target_id,
            created=created,
            skipped=skipped,
            overwritten=overwritten,
            duplicated=duplicated,
            failed=failed,
            errors=tuple(errors),
            truncated=truncated,
        )

    async def _resolve_target(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int | None,
        create_collection_name: str | None,
    ) -> int:
        name = (create_collection_name or "").strip()
        if name:
            row = await self._collections.create(
                session,
                user_id=user_id,
                collection_type=CollectionType.CALENDAR,
                name=name,
                supported_components=["VEVENT", "VTODO"],
            )
            return row.id
        if collection_id is None:
            raise InvalidPayloadError("需要 collection_id 或 create_collection_name")
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if collection.type != CollectionType.CALENDAR:
            raise InvalidPayloadError("目标必须是日历集合", collection_id=collection_id)
        self._collections.assert_writable(collection)
        return collection.id
