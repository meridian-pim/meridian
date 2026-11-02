"""WebDAV / CalDAV XML 命名空间与安全解析、构造辅助。

本模块是 L1 适配层：可以使用 lxml，禁止 import ``meridian.db`` 或 SQLAlchemy。
"""

from __future__ import annotations

from copy import deepcopy

from lxml import etree

from meridian.core.errors import InvalidPayloadError

NS_DAV = "DAV:"
NS_CALDAV = "urn:ietf:params:xml:ns:caldav"
NS_CARDDAV = "urn:ietf:params:xml:ns:carddav"
NS_ICAL = "http://apple.com/ns/ical/"
NS_CS = "http://calendarserver.org/ns/"

# 序列化时使用的推荐前缀。
NSMAP: dict[str, str] = {
    "D": NS_DAV,
    "C": NS_CALDAV,
    "CARD": NS_CARDDAV,
    "A": NS_ICAL,
    "CS": NS_CS,
}

_DTD_MARKERS = (b"<!DOCTYPE", b"<!ENTITY")


def qn(ns: str, local: str) -> str:
    """Clark notation '{ns}local'."""
    return f"{{{ns}}}{local}"


def qn_dav(local: str) -> str:
    return qn(NS_DAV, local)


def qn_caldav(local: str) -> str:
    return qn(NS_CALDAV, local)


def qn_carddav(local: str) -> str:
    return qn(NS_CARDDAV, local)


def qn_ical(local: str) -> str:
    return qn(NS_ICAL, local)


def qn_cs(local: str) -> str:
    return qn(NS_CS, local)


DAV_PROP = qn_dav("prop")
DAV_PROPFIND = qn_dav("propfind")
DAV_ALLPROP = qn_dav("allprop")
DAV_PROPNAME = qn_dav("propname")
DAV_HREF = qn_dav("href")
DAV_MULTISTATUS = qn_dav("multistatus")
DAV_RESPONSE = qn_dav("response")
DAV_PROPSTAT = qn_dav("propstat")
DAV_STATUS = qn_dav("status")
DAV_ERROR = qn_dav("error")
DAV_RESOURCETYPE = qn_dav("resourcetype")
DAV_COLLECTION = qn_dav("collection")
DAV_DISPLAYNAME = qn_dav("displayname")

PROP = DAV_PROP
PROPFIND = DAV_PROPFIND
ALLPROP = DAV_ALLPROP
PROPNAME = DAV_PROPNAME
HREF = DAV_HREF
MULTISTATUS = DAV_MULTISTATUS
RESPONSE = DAV_RESPONSE
PROPSTAT = DAV_PROPSTAT
STATUS = DAV_STATUS
ERROR = DAV_ERROR
RESOURCETYPE = DAV_RESOURCETYPE
DISPLAYNAME = DAV_DISPLAYNAME


def element(
    ns: str,
    local: str,
    text: str | None = None,
    *,
    nsmap: dict[str, str] | None = None,
) -> etree._Element:
    """Create an element. If text is not None, set .text."""
    el = etree.Element(qn(ns, local), nsmap=nsmap)
    if text is not None:
        el.text = text
    return el


def subelement(
    parent: etree._Element,
    ns: str,
    local: str,
    text: str | None = None,
) -> etree._Element:
    el = etree.SubElement(parent, qn(ns, local))
    if text is not None:
        el.text = text
    return el


def parse_xml(data: bytes) -> etree._Element:
    """Secure parse. Empty or malformed XML raises InvalidPayloadError.

    Rejects DTD / entity declarations so document-type expansion (XXE) cannot
    leak local files or hit the network.
    """
    if not data.strip():
        raise InvalidPayloadError("空的 XML 数据")
    upper = data.upper()
    if any(marker in upper for marker in _DTD_MARKERS):
        raise InvalidPayloadError("XML 不允许包含 DTD")
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        dtd_validation=False,
        load_dtd=False,
    )
    try:
        # nosemgrep: bandit.B320
        root = etree.fromstring(data, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise InvalidPayloadError("无法解析 XML") from exc
    # lxml-stubs 的 DocInfo 未声明 doctype；运行时有该字段。
    doctype = getattr(root.getroottree().docinfo, "doctype", "")
    if doctype:
        raise InvalidPayloadError("XML 不允许包含 DTD")
    return root


def tostring(root: etree._Element, *, declaration: bool = True) -> bytes:
    """UTF-8 XML. Include XML declaration. Use NSMAP prefixes when possible."""
    serialized = _with_nsmap_prefixes(root)
    return etree.tostring(
        serialized,
        encoding="UTF-8",
        xml_declaration=declaration,
    )


def localname(el: etree._Element) -> str:
    """Strip Clark namespace, return local name."""
    tag = el.tag
    if tag.startswith("{") and "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def namespace(el: etree._Element) -> str:
    tag = el.tag
    if tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return ""


def _with_nsmap_prefixes(root: etree._Element) -> etree._Element:
    """Clone *root* so NSMAP prefixes are declared for serialization."""
    merged: dict[str, str] = dict(NSMAP)
    for prefix, uri in root.nsmap.items():
        if prefix is not None:
            merged[prefix] = uri
    attrib = {str(key): str(value) for key, value in root.attrib.items()}
    clone = etree.Element(root.tag, attrib=attrib, nsmap=merged)
    clone.text = root.text
    clone.tail = root.tail
    for child in root:
        clone.append(deepcopy(child))
    return clone
