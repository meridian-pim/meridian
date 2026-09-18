"""CalDAV REPORT: calendar-multiget / calendar-query / sync-collection。"""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.dav.caldav.calendar_data import parse_calendar_data_element, render_calendar_data
from meridian.dav.caldav.overlay import (
    applies_overlay_view,
    attach_overlay_flags,
    dav_collection_view,
    list_view_members,
    project_view_text,
    resolve_view_resource,
)
from meridian.dav.caldav.query import find_matching_resources, parse_filter
from meridian.dav.deps import current_runtime, dav_root_of, dav_show_original_of
from meridian.dav.errors import supported_report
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
from meridian.dav.webdav.xml import NS_CALDAV, NS_DAV, element, localname, namespace
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import cached_snapshot
from meridian.domain.collections.service import CollectionService

_DEFAULT_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "getetag"),
    (NS_CALDAV, "calendar-data"),
)
_CALENDAR_DATA = (NS_CALDAV, "calendar-data")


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
    if ns == NS_CALDAV and name == "calendar-multiget":
        return await handle_multiget(request, session, user, path_user, slug, root)
    if ns == NS_CALDAV and name == "calendar-query":
        return await handle_query(request, session, user, path_user, slug, root)
    if ns == NS_DAV and name == "sync-collection":
        from meridian.dav.caldav.sync import handle_sync_collection

        return await handle_sync_collection(request, session, user, path_user, slug, root)
    return supported_report()


async def handle_multiget(
    request: Request, session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "calendar", slug)
    requested, calendar_data_el = requested_props(root)
    runtime = await current_runtime(session)
    default_tzid = user.default_tzid or runtime.users.default_tzid
    dav_root = dav_root_of(request)
    coll_view = await dav_collection_view(
        request,
        session,
        user,
        collection,
        collection_path(path_user, slug, root=dav_root),
    )
    responses: list[HrefResponse] = []
    for href_text in _href_texts(root):
        filename = filename_from_href(href_text)
        try:
            resource = await resolve_view_resource(
                request, session, user, collection, filename, default_tzid=default_tzid
            )
        except NotFoundError:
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
                calendar_data_el=calendar_data_el,
                coll_view=coll_view,
            )
        )
    return multistatus_response(responses)


async def handle_query(
    request: Request, session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "calendar", slug)
    requested, calendar_data_el = requested_props(root)
    filters = parse_filter(root)
    runtime = await current_runtime(session)
    default_tzid = user.default_tzid or runtime.users.default_tzid
    dav_root = dav_root_of(request)
    coll_view = await dav_collection_view(
        request,
        session,
        user,
        collection,
        collection_path(path_user, slug, root=dav_root),
    )
    members = await list_view_members(request, session, user, collection, default_tzid=default_tzid)
    matched = await find_matching_resources(
        session,
        collection.id,
        filters,
        runtime=runtime,
        default_tzid=default_tzid,
        user_id=user.id,
        apply_overlay=applies_overlay_view(collection, dav_show_original_of(request)),
        members=members,
    )
    responses = [
        resource_href_response(
            request=request,
            user=user,
            path_user=path_user,
            slug=slug,
            collection=collection,
            resource=resource,
            requested=requested,
            calendar_data_el=calendar_data_el,
            coll_view=coll_view,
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
    calendar_data_el: etree._Element | None = None
    for el in _elements(prop_el):
        names.append((namespace(el), localname(el)))
        if namespace(el) == NS_CALDAV and localname(el) == "calendar-data":
            calendar_data_el = el
    return names, calendar_data_el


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
    calendar_data_el: etree._Element | None,
    home: str = "calendars",
    coll_view: Any | None = None,
) -> HrefResponse:
    dav_root = dav_root_of(request)
    filename = str(resource.href)
    href = resource_path(path_user, slug, filename, home=home, root=dav_root)
    want_data = _CALENDAR_DATA in requested
    runtime = _runtime_of(request)
    view = coll_view or collection_view(
        collection, collection_path(path_user, slug, home=home, root=dav_root)
    )
    ctx = attach_overlay_flags(
        PropContext(
            kind=ResourceKind.RESOURCE,
            href=href,
            principal=principal_view(user),
            dav_root=dav_root,
            collection=view,
            resource=resource_view(resource, include_data=want_data),
            max_resource_size=runtime.dav.max_resource_size,
            default_calendar_color=runtime.collections.default_calendar_color,
        ),
        view,
    )
    eval_names = [item for item in requested if item != _CALENDAR_DATA]
    propstats = evaluate_props(eval_names, ctx, mode="prop")
    if want_data:
        data_el = _calendar_data_element(
            request,
            resource,
            calendar_data_el,
            user.default_tzid or runtime.users.default_tzid,
            runtime,
        )
        if data_el is None:
            propstats.append(Propstat(status=404, props=[empty_prop(*_CALENDAR_DATA)]))
        else:
            propstats.append(Propstat(status=200, props=[data_el]))
        propstats = merge_propstats(propstats)
    return HrefResponse(href=href, propstats=propstats)


def _calendar_data_element(
    request: Request,
    resource: Any,
    calendar_data_el: etree._Element | None,
    default_tzid: str,
    runtime: RuntimeSettings,
) -> etree._Element | None:
    raw = resource.raw_data
    if raw is None:
        return None
    spec = parse_calendar_data_element(calendar_data_el)
    overlay_rows = tuple(getattr(resource, "overlay_rows", ()) or ())
    source_raw = getattr(resource, "source_raw", None)
    collection_id = getattr(resource, "collection_id", None)
    try:
        if spec.identity:
            text = str(raw)
        else:
            base = (
                str(source_raw) if spec.expand is not None and source_raw is not None else str(raw)
            )
            text = render_calendar_data(
                base,
                spec,
                default_tzid=default_tzid,
                max_instances=runtime.occurrence.max_per_resource,
                overlay_rows=overlay_rows or None,
                collection_id=int(collection_id) if collection_id is not None else None,
            )
    except InvalidPayloadError:
        text = str(raw)
    text = project_view_text(request, text)
    return element(NS_CALDAV, "calendar-data", text)


def _href_texts(root: etree._Element) -> list[str]:
    hrefs: list[str] = []
    for child in _elements(root):
        if namespace(child) == NS_DAV and localname(child) == "href":
            hrefs.append((child.text or "").strip())
    return hrefs


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
