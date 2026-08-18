"""``{type}/{id}``：event / task / contact，id 可为数字或 ``uid:``。"""

from __future__ import annotations

from typing import Any

from fastapi import Request

from meridian.api.deps import resource_service
from meridian.api.ids import parse_resource_ref
from meridian.core.errors import InvalidPayloadError, NotFoundError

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
    session: Any,
    request: Request,
    user: Any,
    kind: str,
    resource_id: str,
    *,
    include_deleted: bool = False,
) -> Any:
    expected = component_for(kind)
    ref_kind, value = parse_resource_ref(resource_id)
    resources = resource_service(request)
    if ref_kind == "uid":
        resource = await resources.get_owned_by_uid(
            session, user.id, str(value), include_deleted=include_deleted
        )
    else:
        resource = await resources.get_owned(
            session, user.id, int(value), include_deleted=include_deleted
        )
    if resource.component_type != expected:
        raise NotFoundError("资源不存在", type=kind, resource_id=resource.id)
    return resource
