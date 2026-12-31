"""回收站：已软删资源的列表与恢复。

事务边界：调用方持有 session。list 只查询；restore 只 flush，不 commit。
副作用：restore 走 ResourceService.restore（投影重建、resource_versions、
collection_changes）。
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from re import IGNORECASE, MULTILINE
from re import compile as re_compile

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.resource import DavResource
from meridian.db.types import ComponentType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService

_KIND_TO_COMPONENT = {
    "event": ComponentType.VEVENT,
    "task": ComponentType.VTODO,
    "contact": ComponentType.VCARD,
    "journal": ComponentType.VJOURNAL,
}
_TRASH_KINDS = frozenset({"event", "task", "contact", "journal", "other"})


@dataclass(slots=True)
class TrashPage:
    items: list[DavResource]
    next_cursor: str | None


class TrashService:
    def __init__(self, runtime: RuntimeSettings) -> None:
        self._runtime = runtime
        self._repo = ResourceRepository()
        self._resources = ResourceService(runtime)

    async def list(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        type: str | None = None,
        types: list[str] | None = None,
        q: str | None = None,
        deleted_after: datetime | None = None,
        deleted_before: datetime | None = None,
        order: str = "desc",
        limit: int,
        cursor: str | None = None,
        restorable_only: bool = False,
    ) -> TrashPage:
        """列出当前用户已软删且集合仍存活的资源，按 deleted_at、id 降序。

        事务边界：调用方持有 session；只查询。
        """
        if limit < 1:
            raise InvalidPayloadError("limit 必须为正整数", limit=limit)
        if order not in {"asc", "desc"}:
            raise InvalidPayloadError("非法回收站排序", order=order)
        if (
            deleted_after is not None
            and deleted_before is not None
            and deleted_after >= deleted_before
        ):
            raise InvalidPayloadError("deleted_after 必须早于 deleted_before")
        if types is None:
            component_type = _component_type(type)
            component_types = None
            include_other_types = False
        else:
            normalized = {kind.strip().casefold() for kind in types}
            invalid = normalized - _TRASH_KINDS
            if invalid:
                raise InvalidPayloadError("不支持的回收站类型", types=sorted(invalid))
            if not normalized:
                component_type = None
                component_types = None
                include_other_types = False
            else:
                component_type = None
                component_types = tuple(
                    str(_KIND_TO_COMPONENT[kind])
                    for kind in sorted(normalized & _KIND_TO_COMPONENT.keys())
                )
                include_other_types = "other" in normalized
        before = _decode_cursor(cursor)
        rows = await self._repo.list_deleted_for_user(
            session,
            user_id,
            component_type=component_type,
            component_types=component_types,
            include_other_types=include_other_types,
            restorable_only=restorable_only,
            q=q.strip() if q and q.strip() else None,
            deleted_after=deleted_after,
            deleted_before=deleted_before,
            order=order,
            limit=limit + 1,
            before_deleted_at=None if before is None else before[0],
            before_id=None if before is None else before[1],
        )
        has_more = len(rows) > limit
        items = rows[:limit]
        next_cursor = None
        if has_more and items:
            last = items[-1]
            if last.deleted_at is not None:
                next_cursor = _encode_cursor(last.deleted_at, last.id)
        return TrashPage(items=items, next_cursor=next_cursor)

    async def restore(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        meta: WriteMeta,
    ) -> PutResult:
        """恢复回收站中的资源。集合已删时 CollectionService.get 会 404。

        事务边界：调用方持有 session；只 flush，不 commit。
        """
        resource = await self._resources.get_owned(
            session, user_id, resource_id, include_deleted=True
        )
        if resource.deleted_at is None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        return await self._resources.restore(session, resource_id=resource.id, meta=meta)


def _component_type(kind: str | None) -> str | None:
    if kind is None or kind == "":
        return None
    mapped = _KIND_TO_COMPONENT.get(kind.strip().casefold())
    if mapped is None:
        raise InvalidPayloadError("不支持的回收站类型", type=kind)
    return mapped


def _encode_cursor(deleted_at: datetime, resource_id: int) -> str:
    payload = {"deleted_at": deleted_at.isoformat(), "id": resource_id}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> tuple[datetime, int] | None:
    if cursor is None or cursor == "":
        return None
    padding = "=" * (-len(cursor) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor + padding))
    except (ValueError, json.JSONDecodeError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    if not isinstance(payload, dict):
        raise InvalidPayloadError("非法 cursor")
    raw_ts = payload.get("deleted_at")
    raw_id = payload.get("id")
    if not isinstance(raw_ts, str) or not isinstance(raw_id, int):
        raise InvalidPayloadError("非法 cursor")
    try:
        deleted_at = datetime.fromisoformat(raw_ts)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return deleted_at, raw_id


_SUMMARY_LINE = re_compile(
    r"^(?:[A-Za-z0-9-]+\.)?SUMMARY(?:;[^:]*)?:(.*)$",
    IGNORECASE | MULTILINE,
)
_FN_LINE = re_compile(
    r"^(?:[A-Za-z0-9-]+\.)?FN(?:;[^:]*)?:(.*)$",
    IGNORECASE | MULTILINE,
)


def title_from_raw(component_type: str, raw_data: str) -> str | None:
    """投影被软删清空后的兜底：从已加载的 raw_data 取 SUMMARY / FN，不是完整解析。"""
    pattern = _FN_LINE if component_type == "VCARD" else _SUMMARY_LINE
    match = pattern.search(raw_data.replace("\r\n", "\n").replace("\r", "\n"))
    if match is None:
        return None
    value = match.group(1).strip()
    return value or None
