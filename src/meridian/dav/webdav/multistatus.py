"""207 Multi-Status XML constructor."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from http import HTTPStatus

from lxml import etree
from starlette.responses import Response

from meridian.dav.webdav.xml import NS_DAV, NSMAP, element, subelement, tostring


@dataclass
class Propstat:
    status: int  # 200, 403, 404, ...
    props: list[etree._Element] = field(default_factory=list)
    error_local: str | None = None  # optional DAV: error child localname
    error_ns: str = NS_DAV


@dataclass
class HrefResponse:
    href: str  # must be the request-URI style path, ending with / for collections
    propstats: list[Propstat] = field(default_factory=list)
    status: int | None = None  # if set, emit <D:status> at response level


def http_status_line(code: int) -> str:
    """'HTTP/1.1 200 OK' — include reason phrase. Use http.HTTPStatus."""
    try:
        reason = HTTPStatus(code).phrase
    except ValueError:
        return f"HTTP/1.1 {code}"
    return f"HTTP/1.1 {code} {reason}"


def merge_propstats(propstats: list[Propstat]) -> list[Propstat]:
    """Merge by status code, preserving first-seen status order."""
    grouped: dict[int, Propstat] = {}
    order: list[int] = []
    for item in propstats:
        existing = grouped.get(item.status)
        if existing is None:
            grouped[item.status] = Propstat(
                status=item.status,
                props=list(item.props),
                error_local=item.error_local,
                error_ns=item.error_ns,
            )
            order.append(item.status)
            continue
        existing.props.extend(item.props)
        if existing.error_local is None and item.error_local is not None:
            existing.error_local = item.error_local
            existing.error_ns = item.error_ns
    return [grouped[status] for status in order]


def build_multistatus(
    responses: list[HrefResponse],
    *,
    nsmap: dict[str, str] | None = None,
    extra_children: list[etree._Element] | None = None,
) -> etree._Element:
    """Root <D:multistatus> with xmlns prefixes from NSMAP."""
    root = element(NS_DAV, "multistatus", nsmap=NSMAP if nsmap is None else nsmap)
    for href_response in responses:
        response_el = subelement(root, NS_DAV, "response")
        subelement(response_el, NS_DAV, "href", href_response.href)
        if href_response.status is not None:
            subelement(response_el, NS_DAV, "status", http_status_line(href_response.status))
        for propstat in merge_propstats(href_response.propstats):
            propstat_el = subelement(response_el, NS_DAV, "propstat")
            prop_el = subelement(propstat_el, NS_DAV, "prop")
            for child in propstat.props:
                prop_el.append(deepcopy(child))
            subelement(propstat_el, NS_DAV, "status", http_status_line(propstat.status))
            if propstat.error_local is not None:
                error_el = subelement(propstat_el, NS_DAV, "error")
                subelement(error_el, propstat.error_ns, propstat.error_local)
    for child in extra_children or ():
        root.append(deepcopy(child))
    return root


class XmlResponse(Response):
    media_type = "application/xml; charset=utf-8"


def multistatus_response(
    responses: list[HrefResponse],
    *,
    status_code: int = 207,
    extra_children: list[etree._Element] | None = None,
    sync_token: str | None = None,
    truncated: bool = False,
) -> XmlResponse:
    """Build 207 Multi-Status XML body."""
    extras: list[etree._Element] = list(extra_children or [])
    if sync_token is not None:
        extras.append(element(NS_DAV, "sync-token", sync_token))
    if truncated:
        extras.append(element(NS_DAV, "number-of-matches-within-limits"))
    root = build_multistatus(responses, extra_children=extras)
    return XmlResponse(content=tostring(root), status_code=status_code)
