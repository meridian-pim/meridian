"""Addressbook collection PROPFIND / PROPPATCH / MKCOL / DELETE."""

from __future__ import annotations

from typing import Any, Literal

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError
from meridian.dav.carddav.util import HOME, compat_project_vcard, eval_one, write_meta
from meridian.dav.deps import current_runtime, dav_compat_of, dav_root_of
from meridian.dav.errors import cannot_modify_protected_property
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import collection_path, resource_path
from meridian.dav.views import collection_view, principal_view, resource_view
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import HrefResponse, Propstat, multistatus_response
from meridian.dav.webdav.props import (
    PropContext,
    ResourceKind,
    empty_prop,
    is_writable,
    requested_prop_names,
)
from meridian.dav.webdav.xml import (
    DAV_PROP,
    NS_CARDDAV,
    NS_DAV,
    localname,
    namespace,
    qn_carddav,
    qn_dav,
)
from meridian.domain.collections.service import UNSET, CollectionService
from meridian.domain.resources.repository import ResourceRepository

_DAV_PROPERTYUPDATE = qn_dav("propertyupdate")
_DAV_SET = qn_dav("set")
_DAV_REMOVE = qn_dav("remove")
_DAV_MKCOL = qn_dav("mkcol")
_CARDDAV_ADDRESSBOOK = qn_carddav("addressbook")

_DISPLAYNAME = (NS_DAV, "displayname")
_ADDRESSBOOK_DESCRIPTION = (NS_CARDDAV, "addressbook-description")
_ADDRESS_DATA = (NS_CARDDAV, "address-data")
_RESOURCETYPE = (NS_DAV, "resourcetype")


def _element_children(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]


def _elem_text(el: etree._Element) -> str:
    return (el.text or "").strip()


def _iter_set_remove_props(
    root: etree._Element, *, allow_remove: bool
) -> list[tuple[Literal["set", "remove"], etree._Element]]:
    items: list[tuple[Literal["set", "remove"], etree._Element]] = []
    for child in _element_children(root):
        if child.tag == _DAV_SET:
            action: Literal["set", "remove"] = "set"
        elif child.tag == _DAV_REMOVE:
            if not allow_remove:
                raise InvalidPayloadError("MKCOL 体结构无效")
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


def _resourcetype_has_addressbook(el: etree._Element) -> bool:
    return any(child.tag == _CARDDAV_ADDRESSBOOK for child in _element_children(el))


async def _load_addressbook(session: Any, user: Any, slug: str) -> Any:
    return await CollectionService().get_by_slug(session, user.id, "addressbook", slug)


async def propfind_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    depth = parse_depth(request.headers.get("depth"), default="0")
    xml_root = await parse_xml_body(request)
    mode, names = requested_prop_names(xml_root)

    col = await _load_addressbook(session, user, slug)
    runtime = await current_runtime(session)
    root = dav_root_of(request)
    href = collection_path(path_user, slug, home=HOME, root=root)
    coll_view = collection_view(col, href)
    ctx = PropContext(
        kind=ResourceKind.COLLECTION,
        href=href,
        principal=principal_view(user),
        dav_root=root,
        collection=coll_view,
        max_resource_size=runtime.dav.max_resource_size,
        default_calendar_color=runtime.collections.default_calendar_color,
    )
    responses = [eval_one(ctx, mode, names)]
    if depth == "1":
        live = await ResourceRepository().list_live(session, col.id)
        want_data = mode == "prop" and _ADDRESS_DATA in names
        for res in live:
            res_href = resource_path(path_user, slug, res.href, home=HOME, root=root)
            address_data = None
            if want_data and dav_compat_of(request) and res.raw_data is not None:
                address_data = compat_project_vcard(request, res.raw_data)
            responses.append(
                eval_one(
                    PropContext(
                        kind=ResourceKind.RESOURCE,
                        href=res_href,
                        principal=principal_view(user),
                        dav_root=root,
                        collection=coll_view,
                        resource=resource_view(
                            res, include_data=want_data, address_data=address_data
                        ),
                        max_resource_size=runtime.dav.max_resource_size,
                        default_calendar_color=runtime.collections.default_calendar_color,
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
    for action, el in ops:
        key = (namespace(el), localname(el))
        if action == "set":
            if key == _DISPLAYNAME:
                name = _elem_text(el)
            elif key == _ADDRESSBOOK_DESCRIPTION:
                description = _elem_text(el) or None
        elif key == _DISPLAYNAME:
            raise InvalidPayloadError("集合名称不能为空")
        elif key == _ADDRESSBOOK_DESCRIPTION:
            description = None

    col = await _load_addressbook(session, user, slug)
    await CollectionService().update(
        session,
        col.id,
        name=name,
        description=description,
    )

    patched = [empty_prop(namespace(el), localname(el)) for _action, el in ops]
    href = collection_path(path_user, slug, home=HOME, root=dav_root_of(request))
    return multistatus_response(
        [HrefResponse(href=href, propstats=[Propstat(status=200, props=patched)])]
    )


async def mkcol(request: Request, session: Any, user: Any, path_user: str, slug: str) -> Response:
    xml_root = await parse_xml_body(request)
    if xml_root is None:
        raise InvalidPayloadError("MKCOL 必须包含 CARDDAV:addressbook")
    if xml_root.tag != _DAV_MKCOL:
        raise InvalidPayloadError("MKCOL 体必须是 D:mkcol")
    name = slug
    description: str | None = None
    saw_addressbook = False
    for _action, el in _iter_set_remove_props(xml_root, allow_remove=False):
        key = (namespace(el), localname(el))
        if key == _DISPLAYNAME:
            name = _elem_text(el) or slug
        elif key == _ADDRESSBOOK_DESCRIPTION:
            description = _elem_text(el) or None
        elif key == _RESOURCETYPE:
            if not _resourcetype_has_addressbook(el):
                raise InvalidPayloadError("MKCOL resourcetype 必须包含 CARDDAV:addressbook")
            saw_addressbook = True
    if not saw_addressbook:
        raise InvalidPayloadError("MKCOL resourcetype 必须包含 CARDDAV:addressbook")

    await CollectionService().create_with_slug(
        session,
        user_id=user.id,
        collection_type="addressbook",
        slug=slug,
        name=name,
        description=description,
    )
    location = collection_path(path_user, slug, home=HOME, root=dav_root_of(request))
    return Response(status_code=201, headers={"Location": location})


async def delete_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    col = await _load_addressbook(session, user, slug)
    runtime = await current_runtime(session)
    await CollectionService().soft_delete(
        session, col.id, runtime=runtime, meta=write_meta(request, user)
    )
    return Response(status_code=204)
