"""CardDAV REPORT: addressbook-multiget / addressbook-query / sync-collection。"""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError
from meridian.dav.carddav.address_data import parse_address_data_element, render_address_data
from meridian.dav.carddav.query import find_matching_resources, parse_filter, parse_limit
from meridian.dav.compat.profiles import match_profile
from meridian.dav.deps import current_runtime, dav_compat_of, dav_root_of
from meridian.dav.errors import number_of_matches_within_limits, supported_report
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import collection_path, resource_path
from meridian.dav.views import collection_view, principal_view, resource_view
from meridian.dav.webdav.multistatus import (
    HrefResponse,
    Propstat,
    merge_propstats,
    multistatus_response,
)
from meridian.dav.webdav.props import PropContext, ResourceKind, empty_prop, evaluate_props
from meridian.dav.webdav.xml import NS_CARDDAV, NS_DAV, element, localname, namespace
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import cached_snapshot
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository

_HOME = "addressbooks"
_DEFAULT_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "getetag"),
    (NS_CARDDAV, "address-data"),
)
_ADDRESS_DATA = (NS_CARDDAV, "address-data")


def _runtime_of(request: Request) -> RuntimeSettings:
    """优先用 current_user 挂到 request.state 的快照，否则读进程缓存。"""
    runtime = getattr(request.state, "runtime", None)
    if isinstance(runtime, RuntimeSettings):
        return runtime
    return cached_snapshot()


async def report_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    root = await parse_xml_body(request)
    if root is None:
        raise InvalidPayloadError("REPORT 体不能为空")
    ns = namespace(root)
    name = localname(root)
    if ns == NS_CARDDAV and name == "addressbook-multiget":
        return await handle_multiget(request, session, user, path_user, slug, root)
    if ns == NS_CARDDAV and name == "addressbook-query":
        return await handle_query(request, session, user, path_user, slug, root)
    if ns == NS_DAV and name == "sync-collection":
        from meridian.dav.caldav.sync import handle_sync_collection

        return await handle_sync_collection(
            request,
            session,
            user,
            path_user,
            slug,
            root,
            collection_type="addressbook",
            home=_HOME,
            href_builder=_href_builder,
            parse_requested=requested_props,
        )
    return supported_report()


async def handle_multiget(
    request: Request, session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "addressbook", slug)
    requested, address_data_el = requested_props(root)
    repo = ResourceRepository()
    responses: list[HrefResponse] = []
    for href_text in _href_texts(root):
        filename = filename_from_href(href_text)
        resource = await repo.get_by_href(session, collection.id, filename)
        if resource is None or resource.deleted_at is not None:
            responses.append(missing_href_response(href_text, requested))
            continue
        responses.append(
            resource_href_response(
                request=request,
                user=user,
                path_user=path_user,
                slug=slug,
                collection=collection,
                resource=resource,
                requested=requested,
                address_data_el=address_data_el,
            )
        )
    return multistatus_response(responses)


async def handle_query(
    request: Request, session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "addressbook", slug)
    requested, address_data_el = requested_props(root)
    filt = parse_filter(root)
    limit = parse_limit(root)
    runtime = await current_runtime(session)
    matched = await find_matching_resources(session, collection.id, filt, runtime=runtime)
    if limit is not None and len(matched) > limit:
        return number_of_matches_within_limits()
    responses = [
        resource_href_response(
            request=request,
            user=user,
            path_user=path_user,
            slug=slug,
            collection=collection,
            resource=resource,
            requested=requested,
            address_data_el=address_data_el,
        )
        for resource in matched
    ]
    return multistatus_response(responses)


def requested_props(root: etree._Element) -> tuple[list[tuple[str, str]], etree._Element | None]:
    prop_el = None
    for child in _elements(root):
        if namespace(child) == NS_DAV and localname(child) == "prop":
            prop_el = child
            break
    if prop_el is None:
        return list(_DEFAULT_PROPS), None
    names: list[tuple[str, str]] = []
    address_data_el: etree._Element | None = None
    for el in _elements(prop_el):
        names.append((namespace(el), localname(el)))
        if namespace(el) == NS_CARDDAV and localname(el) == "address-data":
            address_data_el = el
    return names, address_data_el


def filename_from_href(href_text: str) -> str:
    path = href_text.strip().split("?", 1)[0].split("#", 1)[0]
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    return unquote(segment)


def missing_href_response(href_text: str, requested: list[tuple[str, str]]) -> HrefResponse:
    propstats: list[Propstat] = []
    if requested:
        propstats.append(
            Propstat(status=404, props=[empty_prop(ns, name) for ns, name in requested])
        )
    return HrefResponse(href=href_text, status=404, propstats=propstats)


def resource_href_response(
    *,
    request: Request,
    user: Any,
    path_user: str,
    slug: str,
    collection: Any,
    resource: Any,
    requested: list[tuple[str, str]],
    address_data_el: etree._Element | None = None,
    calendar_data_el: etree._Element | None = None,
) -> HrefResponse:
    del calendar_data_el
    dav_root = dav_root_of(request)
    filename = str(resource.href)
    href = resource_path(path_user, slug, filename, home=_HOME, root=dav_root)
    want_data = _ADDRESS_DATA in requested
    projected = _compat_body(request, resource.raw_data) if want_data else None
    runtime = _runtime_of(request)
    ctx = PropContext(
        kind=ResourceKind.RESOURCE,
        href=href,
        principal=principal_view(user),
        dav_root=dav_root,
        collection=collection_view(
            collection, collection_path(path_user, slug, home=_HOME, root=dav_root)
        ),
        resource=resource_view(resource, include_data=want_data, address_data=projected),
        max_resource_size=runtime.dav.max_resource_size,
        default_calendar_color=runtime.collections.default_calendar_color,
    )
    eval_names = [item for item in requested if item != _ADDRESS_DATA]
    propstats = evaluate_props(eval_names, ctx, mode="prop")
    if want_data:
        data_el = _address_data_element(request, resource, address_data_el)
        if data_el is None:
            propstats.append(Propstat(status=404, props=[empty_prop(*_ADDRESS_DATA)]))
        else:
            propstats.append(Propstat(status=200, props=[data_el]))
        propstats = merge_propstats(propstats)
    return HrefResponse(href=href, propstats=propstats)


def _href_builder(**kwargs: Any) -> HrefResponse:
    data_el = kwargs.pop("calendar_data_el", None)
    kwargs.pop("coll_view", None)
    if "address_data_el" not in kwargs or kwargs["address_data_el"] is None:
        kwargs["address_data_el"] = data_el
    return resource_href_response(**kwargs)


def _address_data_element(
    request: Request,
    resource: Any,
    address_data_el: etree._Element | None,
) -> etree._Element | None:
    raw = resource.raw_data
    if raw is None:
        return None
    text = _compat_body(request, str(raw))
    spec = parse_address_data_element(address_data_el)
    try:
        text = render_address_data(text, spec)
    except InvalidPayloadError:
        return element(NS_CARDDAV, "address-data", text)
    return element(NS_CARDDAV, "address-data", text)


def _compat_body(request: Request, raw: str) -> str:
    if not dav_compat_of(request):
        return raw
    try:
        from meridian.dav.compat.projection import project_vcard
    except ImportError:
        return raw
    projected = project_vcard(raw, match_profile(request.headers.get("user-agent")))
    return projected if isinstance(projected, str) else str(projected)


def _href_texts(root: etree._Element) -> list[str]:
    hrefs: list[str] = []
    for child in _elements(root):
        if namespace(child) == NS_DAV and localname(child) == "href":
            hrefs.append((child.text or "").strip())
    return hrefs


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
