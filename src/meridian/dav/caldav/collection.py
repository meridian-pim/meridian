"""Calendar collection PROPFIND / PROPPATCH / MKCALENDAR / DELETE (Phase 1.3)."""

from __future__ import annotations

from typing import Any, Literal

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError
from meridian.dav.caldav.overlay import (
    attach_overlay_flags,
    dav_collection_view,
    list_view_members,
    project_view_text,
)
from meridian.dav.deps import current_runtime, dav_compat_of, dav_root_of
from meridian.dav.errors import cannot_modify_protected_property
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import collection_path, resource_path
from meridian.dav.views import principal_view, resource_view
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import HrefResponse, Propstat, multistatus_response
from meridian.dav.webdav.props import (
    PropContext,
    ResourceKind,
    empty_prop,
    evaluate_props,
    is_writable,
    requested_prop_names,
)
from meridian.dav.webdav.xml import (
    DAV_PROP,
    NS_CALDAV,
    NS_DAV,
    NS_ICAL,
    localname,
    namespace,
    qn_caldav,
    qn_dav,
)
from meridian.domain.collections.service import UNSET, CollectionService
from meridian.domain.resources.schemas import WriteMeta

_DAV_PROPERTYUPDATE = qn_dav("propertyupdate")
_DAV_SET = qn_dav("set")
_DAV_REMOVE = qn_dav("remove")
_DAV_MKCOL = qn_dav("mkcol")
_CALDAV_MKCALENDAR = qn_caldav("mkcalendar")
_CALDAV_COMP = qn_caldav("comp")

_DISPLAYNAME = (NS_DAV, "displayname")
_CALENDAR_DESCRIPTION = (NS_CALDAV, "calendar-description")
_CALENDAR_COLOR = (NS_ICAL, "calendar-color")
_CALENDAR_ORDER = (NS_ICAL, "calendar-order")
_COMPONENT_SET = (NS_CALDAV, "supported-calendar-component-set")
_CALENDAR_TIMEZONE = (NS_CALDAV, "calendar-timezone")


def _element_children(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]


def _elem_text(el: etree._Element) -> str:
    return (el.text or "").strip()


def _parse_display_order(value: str) -> int:
    try:
        return int(value.strip())
    except ValueError:
        raise InvalidPayloadError("calendar-order 必须是整数", value=value) from None


def _eval_one(ctx: PropContext, mode: str, names: list[tuple[str, str]]) -> HrefResponse:
    stats = evaluate_props(names if mode == "prop" else None, ctx, mode=mode)
    return HrefResponse(href=ctx.href, propstats=stats)


def _iter_set_remove_props(
    root: etree._Element, *, allow_remove: bool
) -> list[tuple[Literal["set", "remove"], etree._Element]]:
    items: list[tuple[Literal["set", "remove"], etree._Element]] = []
    for child in _element_children(root):
        if child.tag == _DAV_SET:
            action: Literal["set", "remove"] = "set"
        elif child.tag == _DAV_REMOVE:
            if not allow_remove:
                raise InvalidPayloadError("MKCALENDAR 体结构无效")
            action = "remove"
        else:
            continue
        prop_els = [el for el in _element_children(child) if el.tag == DAV_PROP]
        if len(prop_els) != len(_element_children(child)):
            raise InvalidPayloadError("DAV:set / DAV:remove 必须包含 DAV:prop")
        for prop_el in prop_els:
            for leaf in _element_children(prop_el):
                items.append((action, leaf))
    return items


def _component_names(el: etree._Element) -> list[str]:
    names: list[str] = []
    for child in _element_children(el):
        if child.tag != _CALDAV_COMP:
            continue
        name = child.get("name")
        if name:
            names.append(name)
    return names


async def _load_calendar(session: Any, user: Any, slug: str) -> Any:
    return await CollectionService().get_by_slug(session, user.id, "calendar", slug)


async def propfind_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    depth = parse_depth(request.headers.get("depth"), default="0")
    xml_root = await parse_xml_body(request)
    mode, names = requested_prop_names(xml_root)

    col = await _load_calendar(session, user, slug)
    runtime = await current_runtime(session)
    root = dav_root_of(request)
    href = collection_path(path_user, slug, root=root)
    coll_view = await dav_collection_view(request, session, user, col, href)
    ctx = attach_overlay_flags(
        PropContext(
            kind=ResourceKind.COLLECTION,
            href=href,
            principal=principal_view(user),
            dav_root=root,
            collection=coll_view,
            max_resource_size=runtime.dav.max_resource_size,
            default_calendar_color=runtime.collections.default_calendar_color,
        ),
        coll_view,
    )
    responses = [_eval_one(ctx, mode, names)]
    if depth == "1":
        default_tzid = user.default_tzid or runtime.users.default_tzid
        live = await list_view_members(request, session, user, col, default_tzid=default_tzid)
        want_data = mode == "prop" and (NS_CALDAV, "calendar-data") in names
        for res in live:
            res_href = resource_path(path_user, slug, res.href, root=root)
            calendar_data = None
            if want_data and res.raw_data is not None:
                calendar_data = project_view_text(request, res.raw_data)
            responses.append(
                _eval_one(
                    attach_overlay_flags(
                        PropContext(
                            kind=ResourceKind.RESOURCE,
                            href=res_href,
                            principal=principal_view(user),
                            dav_root=root,
                            collection=coll_view,
                            resource=resource_view(
                                res, include_data=want_data, calendar_data=calendar_data
                            ),
                            max_resource_size=runtime.dav.max_resource_size,
                            default_calendar_color=runtime.collections.default_calendar_color,
                        ),
                        coll_view,
                    ),
                    mode,
                    names,
                )
            )
    return multistatus_response(responses)


async def proppatch_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    xml_root = await parse_xml_body(request)
    if xml_root is None:
        raise InvalidPayloadError("PROPPATCH 体不能为空")
    if xml_root.tag != _DAV_PROPERTYUPDATE:
        raise InvalidPayloadError("PROPPATCH 体必须是 DAV:propertyupdate")

    ops = _iter_set_remove_props(xml_root, allow_remove=True)
    if any(not is_writable(namespace(el), localname(el)) for _action, el in ops):
        return cannot_modify_protected_property()

    name: Any = UNSET
    description: Any = UNSET
    color: Any = UNSET
    display_order: Any = UNSET
    calendar_timezone: Any = UNSET
    for action, el in ops:
        key = (namespace(el), localname(el))
        if action == "set":
            if key == _DISPLAYNAME:
                name = _elem_text(el)
            elif key == _CALENDAR_DESCRIPTION:
                description = _elem_text(el) or None
            elif key == _CALENDAR_COLOR:
                color = _elem_text(el) or None
            elif key == _CALENDAR_ORDER:
                display_order = _parse_display_order(_elem_text(el))
            elif key == _CALENDAR_TIMEZONE:
                calendar_timezone = _elem_text(el) or None
        elif key == _DISPLAYNAME:
            raise InvalidPayloadError("集合名称不能为空")
        elif key == _CALENDAR_DESCRIPTION:
            description = None
        elif key == _CALENDAR_COLOR:
            color = None
        elif key == _CALENDAR_ORDER:
            display_order = 0
        elif key == _CALENDAR_TIMEZONE:
            calendar_timezone = None

    col = await _load_calendar(session, user, slug)
    await CollectionService().update(
        session,
        col.id,
        name=name,
        description=description,
        color=color,
        display_order=display_order,
        calendar_timezone=calendar_timezone,
    )

    patched = [empty_prop(namespace(el), localname(el)) for _action, el in ops]
    href = collection_path(path_user, slug, root=dav_root_of(request))
    return multistatus_response(
        [HrefResponse(href=href, propstats=[Propstat(status=200, props=patched)])]
    )


async def mkcalendar(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    xml_root = await parse_xml_body(request)
    name = slug
    description: str | None = None
    color: str | None = None
    display_order = 0
    supported_components: list[str] | None = None

    if xml_root is not None:
        if xml_root.tag not in (_CALDAV_MKCALENDAR, _DAV_MKCOL):
            raise InvalidPayloadError("MKCALENDAR 体必须是 C:mkcalendar 或 D:mkcol")
        for _action, el in _iter_set_remove_props(xml_root, allow_remove=False):
            key = (namespace(el), localname(el))
            if key == _DISPLAYNAME:
                name = _elem_text(el) or slug
            elif key == _CALENDAR_DESCRIPTION:
                description = _elem_text(el) or None
            elif key == _CALENDAR_COLOR:
                color = _elem_text(el) or None
            elif key == _CALENDAR_ORDER:
                display_order = _parse_display_order(_elem_text(el))
            elif key == _COMPONENT_SET:
                supported_components = _component_names(el) or None

    await CollectionService().create_with_slug(
        session,
        user_id=user.id,
        collection_type="calendar",
        slug=slug,
        name=name,
        supported_components=supported_components,
        description=description,
        color=color,
        display_order=display_order,
        runtime=await current_runtime(session),
    )
    location = collection_path(path_user, slug, root=dav_root_of(request))
    return Response(status_code=201, headers={"Location": location})


async def delete_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    col = await _load_calendar(session, user, slug)
    runtime = await current_runtime(session)
    await CollectionService().soft_delete(
        session,
        col.id,
        runtime=runtime,
        meta=WriteMeta(
            actor_type="user",
            actor_id=user.id,
            source="compat" if dav_compat_of(request) else "dav",
            client_info=request.headers.get("user-agent"),
        ),
    )
    return Response(status_code=204)
