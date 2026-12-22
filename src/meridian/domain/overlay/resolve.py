"""按数字 id 或 ``uid:`` 解析日历目标。overlay-add 没有 ``dav_resources`` 行。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.types import SourceType
from meridian.domain.collections.service import CollectionService
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.service import ResourceService


@dataclass(frozen=True, slots=True)
class CalendarTarget:
    """事件或待办的解析结果；overlay-add 使用可空的 ``overlay_id`` 标识。"""

    collection: DavCollection
    resource: DavResource | None
    uid: str
    component_type: str
    overlay_id: int | None = None

    @property
    def collection_id(self) -> int:
        return self.collection.id

    @property
    def public_id(self) -> int | str:
        if self.resource is not None:
            return self.resource.id
        return f"uid:{self.uid}"

    @property
    def is_overlay_add(self) -> bool:
        return self.resource is None

    @property
    def is_local(self) -> bool:
        return self.collection.source_type == SourceType.LOCAL


def parse_calendar_ref(value: int | str) -> tuple[str, int | str]:
    """返回 ``("id", int)`` 或 ``("uid", str)``。"""
    if isinstance(value, int):
        if value <= 0:
            raise InvalidPayloadError("非法资源 id", id=value)
        return ("id", value)
    text = str(value).strip()
    if text.startswith("uid:"):
        uid = text[4:].strip()
        if not uid:
            raise InvalidPayloadError("uid 不能为空")
        return ("uid", uid)
    try:
        parsed = int(text)
    except ValueError as exc:
        raise InvalidPayloadError("非法资源 id", id=value) from exc
    if parsed <= 0:
        raise InvalidPayloadError("非法资源 id", id=value)
    return ("id", parsed)


async def resolve_calendar_target(
    session: AsyncSession,
    user_id: int,
    resource_ref: int | str,
    component: str,
    *,
    resources: ResourceService,
    collections: CollectionService | None = None,
    overlay: OverlayService | None = None,
    visible: Callable[[DavResource], bool] | None = None,
) -> CalendarTarget:
    """已有 ``dav_resources`` 优先；否则找 ``kind=add`` 覆盖行。"""
    collections = collections or CollectionService()
    overlay = overlay or OverlayService()
    kind, value = parse_calendar_ref(resource_ref)
    if kind == "id":
        owned = await resources.get_owned(session, user_id, int(value), include_deleted=False)
        return await _from_resource(session, user_id, owned, component, collections)
    uid = str(value)
    resource: DavResource | None
    try:
        resource = await resources.get_owned_by_uid(
            session,
            user_id,
            uid,
            component_type=component if visible is not None else None,
            visible=visible,
        )
    except NotFoundError:
        resource = None
    if resource is not None:
        return await _from_resource(session, user_id, resource, component, collections)
    add = await overlay.get_add_for_user_uid(session, user_id, uid, component_type=component)
    if add is None:
        raise NotFoundError("资源不存在", uid=uid)
    collection = await collections.get_owned(session, user_id, add.collection_id)
    return CalendarTarget(
        collection=collection,
        resource=None,
        uid=add.uid,
        component_type=component,
        overlay_id=add.id,
    )


async def _from_resource(
    session: AsyncSession,
    user_id: int,
    resource: DavResource,
    component: str,
    collections: CollectionService,
) -> CalendarTarget:
    if resource.component_type != component:
        raise NotFoundError("资源不存在", resource_id=resource.id)
    collection = await collections.get_owned(session, user_id, resource.collection_id)
    uid = resource.uid
    if not uid:
        raise NotFoundError("资源不存在", resource_id=resource.id)
    return CalendarTarget(
        collection=collection,
        resource=resource,
        uid=uid,
        component_type=component,
    )
