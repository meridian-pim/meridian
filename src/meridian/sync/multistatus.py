"""解析 207 Multi-Status 与 DAV 错误体。

本模块是 L1 适配层：可以使用 lxml，禁止 import ``meridian.db`` 或 SQLAlchemy。
与 ``meridian.dav.webdav.multistatus`` 的构造方向相反，且不得依赖 Starlette。
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.webdav.xml import (
    DAV_HREF,
    DAV_MULTISTATUS,
    DAV_PROP,
    DAV_PROPSTAT,
    DAV_RESPONSE,
    DAV_STATUS,
    NS_CALDAV,
    NS_CS,
    NS_DAV,
    localname,
    namespace,
    parse_xml,
    qn_dav,
)

__all__ = [
    "MsResponse",
    "MultiStatus",
    "PropValue",
    "href_filename",
    "is_valid_sync_token_error",
    "parse_multistatus",
]


@dataclass(frozen=True, slots=True)
class PropValue:
    """``DAV:prop`` 下的单个属性。"""

    name: str
    namespace: str
    text: str | None
    element_localnames: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MsResponse:
    """``DAV:response`` 解析结果。"""

    href: str
    status: int
    etag: str | None
    displayname: str | None
    ctag: str | None
    calendar_data: str | None
    props: tuple[PropValue, ...]
    is_collection: bool
    is_calendar: bool
    is_deleted: bool


@dataclass(frozen=True, slots=True)
class MultiStatus:
    """207 Multi-Status 文档。"""

    responses: tuple[MsResponse, ...]
    sync_token: str | None
    truncated: bool


def parse_multistatus(data: bytes) -> MultiStatus:
    """解析 207 响应体。根元素必须是 ``DAV:multistatus``。"""

    root = parse_xml(data)
    if root.tag != DAV_MULTISTATUS:
        raise InvalidPayloadError("根元素不是 DAV:multistatus")

    responses: list[MsResponse] = []
    sync_token: str | None = None
    truncated = False
    for child in _element_children(root):
        if child.tag == DAV_RESPONSE:
            responses.append(_parse_response(child))
        elif child.tag == qn_dav("sync-token"):
            text = _element_text(child).strip()
            sync_token = text or None
        elif child.tag == qn_dav("number-of-matches-within-limits"):
            truncated = True
    return MultiStatus(responses=tuple(responses), sync_token=sync_token, truncated=truncated)


def is_valid_sync_token_error(status_code: int, body: bytes) -> bool:
    """判断 DAV 错误体是否含 ``DAV:valid-sync-token``。

    常见于 HTTP 403，其它状态码同样按正文判断。空或无法解析的正文返回 False。
    """

    _ = status_code
    if not body.strip():
        return False
    try:
        root = parse_xml(body)
    except InvalidPayloadError:
        return False
    target = qn_dav("valid-sync-token")
    if root.tag == target:
        return True
    return root.find(f".//{target}") is not None


def href_filename(href: str) -> str:
    """取 href 最后一段路径并 URL 解码。"""

    path = href.strip().split("?", 1)[0].split("#", 1)[0]
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    return unquote(segment)


def _parse_response(response_el: etree._Element) -> MsResponse:
    href = ""
    response_status: int | None = None
    propstat_statuses: list[int] = []
    props: list[PropValue] = []
    etag: str | None = None
    displayname: str | None = None
    ctag: str | None = None
    calendar_data: str | None = None
    is_collection = False
    is_calendar = False
    saw_empty_404 = False

    for child in _element_children(response_el):
        if child.tag == DAV_HREF:
            href = _element_text(child).strip()
        elif child.tag == DAV_STATUS:
            response_status = _parse_status_line(_element_text(child))
        elif child.tag == DAV_PROPSTAT:
            ps_status, ps_props, empty_prop = _parse_propstat(child)
            if ps_status is not None:
                propstat_statuses.append(ps_status)
            if ps_status == 404 and empty_prop:
                saw_empty_404 = True
            prefer = ps_status is None or ps_status == 200
            for prop in ps_props:
                props.append(prop)
                if not prefer:
                    continue
                if prop.namespace == NS_DAV and prop.name == "getetag":
                    etag = prop.text.strip() if prop.text is not None else None
                elif prop.namespace == NS_DAV and prop.name == "displayname":
                    displayname = prop.text.strip() if prop.text is not None else None
                elif prop.namespace == NS_CS and prop.name == "getctag":
                    ctag = prop.text.strip() if prop.text is not None else None
                elif prop.namespace == NS_CALDAV and prop.name == "calendar-data":
                    calendar_data = prop.text
                elif prop.namespace == NS_DAV and prop.name == "resourcetype":
                    is_collection = "collection" in prop.element_localnames
                    is_calendar = "calendar" in prop.element_localnames

    if response_status is not None:
        status = response_status
    elif 200 in propstat_statuses:
        status = 200
    elif propstat_statuses:
        status = propstat_statuses[0]
    else:
        status = 200

    is_deleted = response_status == 404 or (
        saw_empty_404 and 200 not in propstat_statuses and calendar_data is None
    )
    return MsResponse(
        href=href,
        status=status,
        etag=etag,
        displayname=displayname,
        ctag=ctag,
        calendar_data=calendar_data,
        props=tuple(props),
        is_collection=is_collection,
        is_calendar=is_calendar,
        is_deleted=is_deleted,
    )


def _parse_propstat(
    propstat_el: etree._Element,
) -> tuple[int | None, list[PropValue], bool]:
    prop_el: etree._Element | None = None
    status: int | None = None
    for child in _element_children(propstat_el):
        if child.tag == DAV_PROP:
            prop_el = child
        elif child.tag == DAV_STATUS:
            status = _parse_status_line(_element_text(child))
    values: list[PropValue] = []
    if prop_el is not None:
        for child in _element_children(prop_el):
            values.append(_parse_prop(child))
    empty_prop = prop_el is None or not _element_children(prop_el)
    return status, values, empty_prop


def _parse_prop(el: etree._Element) -> PropValue:
    children = _element_children(el)
    child_names = tuple(localname(child) for child in children)
    if children and not (el.text and el.text.strip()):
        text: str | None = None
    else:
        concatenated = _element_text(el)
        text = concatenated if concatenated else None
    return PropValue(
        name=localname(el),
        namespace=namespace(el),
        text=text,
        element_localnames=child_names,
    )


def _parse_status_line(text: str) -> int | None:
    """从 ``HTTP/1.1 200 OK`` / ``HTTP/1.1 404`` 中取出状态码。"""

    parts = text.strip().split()
    if len(parts) >= 2 and parts[1].isdigit():
        return int(parts[1])
    if parts and parts[0].isdigit():
        return int(parts[0])
    for part in parts:
        if part.isdigit() and len(part) == 3:
            return int(part)
    return None


def _element_children(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]


def _element_text(el: etree._Element) -> str:
    return "".join(str(part) for part in el.itertext())
