"""CalDAV REPORT: calendar-multiget / calendar-query (Phase 1.5)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError
from meridian.dav.errors import supported_report
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import collection_path, resource_path
from meridian.dav.views import collection_view, principal_view, resource_view
from meridian.dav.webdav.multistatus import HrefResponse, Propstat, multistatus_response
from meridian.dav.webdav.props import PropContext, ResourceKind, empty_prop, evaluate_props
from meridian.dav.webdav.xml import NS_CALDAV, NS_DAV, localname, namespace
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.recurrence import recurrence_until

_DEFAULT_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "getetag"),
    (NS_CALDAV, "calendar-data"),
)
_EVENT_COMPONENTS = frozenset({"VEVENT", "VTODO"})


async def report_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    root = await parse_xml_body(request)
    if root is None:
        raise InvalidPayloadError("REPORT 体不能为空")
    ns = namespace(root)
    name = localname(root)
    if ns == NS_CALDAV and name == "calendar-multiget":
        return await handle_multiget(session, user, path_user, slug, root)
    if ns == NS_CALDAV and name == "calendar-query":
        return await handle_query(session, user, path_user, slug, root)
    return supported_report()


async def handle_multiget(
    session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "calendar", slug)
    requested = _requested_props(root)
    repo = ResourceRepository()
    responses: list[HrefResponse] = []
    for href_text in _href_texts(root):
        filename = _filename_from_href(href_text)
        resource = await repo.get_by_href(session, collection.id, filename)
        if resource is None or resource.deleted_at is not None:
            responses.append(_missing_href(href_text, requested))
            continue
        responses.append(_live_resource(user, path_user, slug, collection, resource, requested))
    return multistatus_response(responses)


async def handle_query(
    session: Any, user: Any, path_user: str, slug: str, root: etree._Element
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, "calendar", slug)
    requested = _requested_props(root)
    wanted, range_start, range_end = _parse_query_filter(root)
    default_tzid = user.default_tzid or "UTC"
    responses: list[HrefResponse] = []
    for resource in await ResourceRepository().list_live(session, collection.id):
        if resource.component_type not in wanted:
            continue
        if range_start is not None or range_end is not None:
            try:
                parsed = parse_ical(resource.raw_data, default_tzid=default_tzid)
            except InvalidPayloadError:
                continue
            start = range_start or datetime(1, 1, 1, tzinfo=UTC)
            end = range_end or datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)
            if not _overlaps_time_range(parsed, start, end, default_tzid):
                continue
        responses.append(_live_resource(user, path_user, slug, collection, resource, requested))
    return multistatus_response(responses)


def _requested_props(root: etree._Element) -> list[tuple[str, str]]:
    prop_el = None
    for child in _elements(root):
        if namespace(child) == NS_DAV and localname(child) == "prop":
            prop_el = child
            break
    if prop_el is None:
        return list(_DEFAULT_PROPS)
    return [(namespace(el), localname(el)) for el in _elements(prop_el)]


def _href_texts(root: etree._Element) -> list[str]:
    hrefs: list[str] = []
    for child in _elements(root):
        if namespace(child) == NS_DAV and localname(child) == "href":
            hrefs.append((child.text or "").strip())
    return hrefs


def _filename_from_href(href_text: str) -> str:
    path = href_text.strip().split("?", 1)[0].split("#", 1)[0]
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    return unquote(segment)


def _missing_href(href_text: str, requested: list[tuple[str, str]]) -> HrefResponse:
    propstats: list[Propstat] = []
    if requested:
        propstats.append(
            Propstat(status=404, props=[empty_prop(ns, name) for ns, name in requested])
        )
    return HrefResponse(href=href_text, status=404, propstats=propstats)


def _live_resource(
    user: Any,
    path_user: str,
    slug: str,
    collection: Any,
    resource: Any,
    requested: list[tuple[str, str]],
) -> HrefResponse:
    filename = str(resource.href)
    ctx = PropContext(
        kind=ResourceKind.RESOURCE,
        href=resource_path(path_user, slug, filename),
        principal=principal_view(user),
        collection=collection_view(collection, collection_path(path_user, slug)),
        resource=resource_view(resource, include_data=True),
    )
    return HrefResponse(
        href=resource_path(path_user, slug, filename),
        propstats=evaluate_props(requested, ctx, mode="prop"),
    )


def _parse_query_filter(
    root: etree._Element,
) -> tuple[frozenset[str], datetime | None, datetime | None]:
    names: list[str] = []
    range_start: datetime | None = None
    range_end: datetime | None = None
    for child in _elements(root):
        if namespace(child) != NS_CALDAV or localname(child) != "filter":
            continue
        for comp in _comp_filters(child):
            name = (comp.get("name") or "").upper()
            if name:
                names.append(name)
            if name not in _EVENT_COMPONENTS:
                continue
            for nested in _elements(comp):
                if namespace(nested) != NS_CALDAV or localname(nested) != "time-range":
                    continue
                start_raw = nested.get("start")
                end_raw = nested.get("end")
                if start_raw:
                    range_start = _parse_ical_utc(start_raw)
                if end_raw:
                    range_end = _parse_ical_utc(end_raw)
    wanted: set[str] = set()
    if "VEVENT" in names:
        wanted.add("VEVENT")
    if "VTODO" in names:
        wanted.add("VTODO")
    if not wanted:
        wanted = {"VEVENT", "VTODO"}
    return frozenset(wanted), range_start, range_end


def _comp_filters(parent: etree._Element) -> list[etree._Element]:
    found: list[etree._Element] = []
    for child in _elements(parent):
        if namespace(child) != NS_CALDAV or localname(child) != "comp-filter":
            continue
        found.append(child)
        found.extend(_comp_filters(child))
    return found


def _parse_ical_utc(value: str) -> datetime:
    text = value.strip()
    try:
        if text.endswith("Z"):
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if "T" in text:
            return datetime.strptime(text, "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        return datetime.strptime(text, "%Y%m%d").replace(tzinfo=UTC)
    except ValueError as exc:
        raise InvalidPayloadError("无法解析 time-range", value=value) from exc


def _overlaps_time_range(
    parsed: ParsedCalendarObject,
    range_start: datetime,
    range_end: datetime,
    default_tzid: str,
) -> bool:
    if parsed.span.start.utc < range_end and parsed.span.end.utc > range_start:
        return True
    if not parsed.is_recurring:
        return False
    until = recurrence_until(parsed, default_tzid)
    return parsed.span.start.utc < range_end and (until is None or until >= range_start)


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
