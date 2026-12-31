"""``{type}/{id}``：event / task / contact，id 可为数字或 ``uid:``。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.deps import resource_service, rest_token_scopes
from meridian.api.ids import parse_resource_ref
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.domain.overlay.resolve import CalendarTarget, resolve_calendar_target
from meridian.formats.ical.structure import parse_tree
from meridian.formats.vcard.structure import parse_card

TYPE_TO_COMPONENT = {
    "event": "VEVENT",
    "task": "VTODO",
    "contact": "VCARD",
}


def component_for(kind: str) -> str:
    mapped = TYPE_TO_COMPONENT.get(kind.strip().casefold())
    if mapped is None:
        raise InvalidPayloadError("不支持的资源类型", type=kind)
    return mapped


async def load_typed_resource(
    session: AsyncSession,
    request: Request,
    user: Any,
    kind: str,
    resource_id: str,
    *,
    include_deleted: bool = False,
    for_write: bool = False,
) -> DavResource:
    expected = component_for(kind)
    ref_kind, value = parse_resource_ref(resource_id)
    resources = resource_service(request)
    scopes = rest_token_scopes(request)
    visible = _resource_visibility(expected, scopes) if scopes is not None else None
    if ref_kind == "uid":
        resource = await resources.get_owned_by_uid(
            session,
            user.id,
            str(value),
            include_deleted=include_deleted,
            component_type=expected if scopes is not None else None,
            visible=visible,
        )
    else:
        resource = await resources.get_owned(
            session, user.id, int(value), include_deleted=include_deleted
        )
    if resource.component_type != expected:
        raise NotFoundError("资源不存在", type=kind, resource_id=resource.id)
    if visible is not None:
        if not visible(resource):
            raise NotFoundError("资源不存在")
        if for_write:
            resource = await lock_owned_resource(session, user.id, resource)
            if not visible(resource):
                raise NotFoundError("资源不存在")
    return resource


class _ResourceProjection(Protocol):
    @property
    def resource_id(self) -> int | None: ...


def _pat_resource_visible(
    raw_data: str,
    component: str,
    *,
    contact_derived: bool,
    scopes: frozenset[str],
) -> bool:
    if component == "VCARD":
        try:
            parse_card(raw_data, require_single_root=True)
        except InvalidPayloadError:
            return False
        return True
    if contact_derived and "host:contacts.read" not in scopes:
        return False
    # 历史 iCalendar 可以把不同资源类型装在同一个 raw_data 中。
    # 外域组件还可能参与 recurrence 展开，所以列表和详情使用同一可见性检查。
    try:
        tree = parse_tree(raw_data, require_single_root=True)
    except InvalidPayloadError:
        return False
    if tree.name != "VCALENDAR":
        return False
    children = {component: {"VALARM"}, "VTIMEZONE": {"STANDARD", "DAYLIGHT"}}
    return all(
        child.name in children
        and all(sub.name in children[child.name] and not sub.components for sub in child.components)
        for child in tree.components
    )


def _resource_visibility(component: str, scopes: frozenset[str]) -> Callable[[DavResource], bool]:
    def visible(resource: DavResource) -> bool:
        return _pat_resource_visible(
            resource.raw_data,
            component,
            contact_derived=(
                resource.generated_kind is not None or resource.generated_from_id is not None
            ),
            scopes=scopes,
        )

    return visible


async def lock_owned_resource(
    session: AsyncSession,
    user_id: int,
    resource: DavResource,
    *,
    destination_id: int | None = None,
) -> DavResource:
    """锁定本人集合和资源，检查移动、删除及同路径重建。调用方另行复验业务授权。"""
    collection_ids = {resource.collection_id}
    if destination_id is not None:
        collection_ids.add(destination_id)
    try:
        # 先锁集合，再刷新资源。Web 删除走相反顺序，NOWAIT 可避免相互等待。
        owned_stmt = (
            select(DavCollection.id)
            .where(
                DavCollection.id.in_(collection_ids),
                DavCollection.user_id == user_id,
                DavCollection.deleted_at.is_(None),
            )
            .order_by(DavCollection.id)
            .with_for_update(nowait=True)
        )
        owned_ids = set((await session.scalars(owned_stmt)).all())
        if missing := collection_ids - owned_ids:
            raise NotFoundError("集合不存在", collection_id=min(missing))
        stmt = (
            select(DavResource)
            .where(
                DavResource.id == resource.id,
                DavResource.collection_id == resource.collection_id,
                DavResource.component_type == resource.component_type,
                DavResource.generation == resource.generation,
                DavResource.uid == resource.uid,
                DavResource.deleted_at.is_(None),
            )
            .with_for_update(nowait=True)
            .execution_options(populate_existing=True)
        )
        locked = await session.scalar(stmt)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) != "55P03":
            raise
        raise ConflictError("资源正被其他操作修改，请重试") from exc
    if locked is None:
        raise NotFoundError("资源不存在")
    return locked


async def lock_pat_calendar_target(
    request: Request,
    session: AsyncSession,
    user_id: int,
    target: CalendarTarget,
    *,
    destination_id: int | None = None,
) -> None:
    """锁定准备写入的本地日历资源，并在锁内复查可见性。"""
    scopes = rest_token_scopes(request)
    if scopes is None:
        return
    if not target.is_local:
        raise PermissionDeniedError("个人访问令牌仅能写入本地日历")
    if target.resource is not None:
        resource = await lock_owned_resource(
            session, user_id, target.resource, destination_id=destination_id
        )
        if not _resource_visibility(target.component_type, scopes)(resource):
            raise NotFoundError("资源不存在")


async def rest_calendar_target(
    request: Request,
    session: AsyncSession,
    user_id: int,
    resource_id: str,
    component: str,
    *,
    for_write: bool = False,
) -> CalendarTarget:
    """解析当前用户的日程目标，并限制 PAT 可访问的日历资源。"""
    scopes = rest_token_scopes(request)
    visible = _resource_visibility(component, scopes) if scopes is not None else None
    target = await resolve_calendar_target(
        session,
        user_id,
        resource_id,
        component,
        resources=resource_service(request),
        visible=visible,
    )
    if visible is not None and target.resource is not None and not visible(target.resource):
        raise NotFoundError("资源不存在")
    if for_write:
        await lock_pat_calendar_target(request, session, user_id, target)
    return target


async def filter_pat_resources[Projection: _ResourceProjection](
    request: Request,
    session: AsyncSession,
    user_id: int,
    rows: list[Projection],
    component: str,
) -> list[Projection]:
    """从 PAT 的列表剔除混合资源和未授权的联系人派生日程。"""
    scopes = rest_token_scopes(request)
    if scopes is None:
        return rows
    resource_ids = {row.resource_id for row in rows if row.resource_id is not None}
    if not resource_ids:
        return rows
    stmt = (
        select(
            DavResource.id,
            DavResource.raw_data,
            DavResource.generated_kind,
            DavResource.generated_from_id,
        )
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavResource.id.in_(resource_ids),
            DavResource.component_type == component,
            DavResource.deleted_at.is_(None),
            DavCollection.user_id == user_id,
        )
    )
    visible = {
        rid
        for rid, raw_data, generated_kind, generated_from_id in (await session.execute(stmt)).all()
        if _pat_resource_visible(
            raw_data,
            component,
            contact_derived=generated_kind is not None or generated_from_id is not None,
            scopes=scopes,
        )
    }
    return [row for row in rows if row.resource_id is None or row.resource_id in visible]
