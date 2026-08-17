"""WebDAV XML 命名空间、安全解析、Depth 头与 207 Multi-Status。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, Response
from fastapi.testclient import TestClient

from meridian.core.errors import InvalidPayloadError
from meridian.dav.methods import dav_route
from meridian.dav.webdav.depth import InfiniteDepthNotAllowed, parse_depth
from meridian.dav.webdav.multistatus import (
    HrefResponse,
    Propstat,
    XmlResponse,
    build_multistatus,
    merge_propstats,
    multistatus_response,
)
from meridian.dav.webdav.xml import (
    DAV_DISPLAYNAME,
    DAV_PROP,
    DAV_PROPFIND,
    DAV_PROPSTAT,
    DAV_RESPONSE,
    DAV_STATUS,
    NS_DAV,
    NSMAP,
    element,
    localname,
    namespace,
    parse_xml,
    qn,
    qn_dav,
    subelement,
    tostring,
)

pytestmark = pytest.mark.unit


def test_qn_parse_xml_tostring_propfind_roundtrip() -> None:
    assert qn(NS_DAV, "propfind") == "{DAV:}propfind"
    assert qn_dav("propfind") == DAV_PROPFIND

    root = element(NS_DAV, "propfind", nsmap=NSMAP)
    prop = subelement(root, NS_DAV, "prop")
    subelement(prop, NS_DAV, "displayname")

    xml = tostring(root)
    assert xml.startswith(b"<?xml")
    assert b'xmlns:D="DAV:"' in xml or b"xmlns:D='DAV:'" in xml

    parsed = parse_xml(xml)
    assert parsed.tag == DAV_PROPFIND
    assert localname(parsed) == "propfind"
    assert namespace(parsed) == NS_DAV
    prop_el = parsed.find(DAV_PROP)
    assert prop_el is not None
    displayname = prop_el.find(DAV_DISPLAYNAME)
    assert displayname is not None
    assert localname(displayname) == "displayname"


def test_parse_xml_rejects_xxe(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("SUPER_SECRET_XXE_CANARY", encoding="utf-8")
    file_uri = secret.resolve().as_uri()
    payloads = (
        (
            b'<?xml version="1.0"?>\n'
            b"<!DOCTYPE foo [\n"
            b'  <!ENTITY xxe SYSTEM "' + file_uri.encode("ascii") + b'">\n'
            b"]>\n"
            b"<foo>&xxe;</foo>"
        ),
        (
            b'<?xml version="1.0"?>\n'
            b"<!DOCTYPE foo [\n"
            b'  <!ENTITY xxe SYSTEM "http://127.0.0.1:1/secret">\n'
            b"]>\n"
            b"<foo>&xxe;</foo>"
        ),
    )
    for payload in payloads:
        root = None
        try:
            root = parse_xml(payload)
        except InvalidPayloadError:
            continue
        leaked = "".join(str(chunk) for chunk in root.itertext())
        assert "SUPER_SECRET_XXE_CANARY" not in leaked
        assert "root:" not in leaked


def test_parse_xml_empty_or_garbage_raises() -> None:
    with pytest.raises(InvalidPayloadError):
        parse_xml(b"")
    with pytest.raises(InvalidPayloadError):
        parse_xml(b"   \n\t")
    with pytest.raises(InvalidPayloadError):
        parse_xml(b"not xml")
    with pytest.raises(InvalidPayloadError):
        parse_xml(b"<propfind>")


def test_parse_depth_values() -> None:
    assert parse_depth(None) == "0"
    assert parse_depth("1") == "1"
    assert parse_depth(None, default="1") == "1"
    with pytest.raises(InfiniteDepthNotAllowed):
        parse_depth(" infinity ")
    with pytest.raises(InvalidPayloadError):
        parse_depth("2")


def test_merge_propstats_groups_200_and_404() -> None:
    displayname = element(NS_DAV, "displayname", "Work")
    missing = element(NS_DAV, "unknown-prop")
    extra = element(NS_DAV, "resourcetype")
    merged = merge_propstats(
        [
            Propstat(status=200, props=[displayname]),
            Propstat(status=404, props=[missing]),
            Propstat(status=200, props=[extra]),
        ]
    )
    assert [item.status for item in merged] == [200, 404]
    assert len(merged[0].props) == 2
    assert len(merged[1].props) == 1


def test_build_multistatus_displayname_200_and_unknown_404() -> None:
    href = "/dav/calendars/u/cal/"
    root = build_multistatus(
        [
            HrefResponse(
                href=href,
                propstats=[
                    Propstat(status=200, props=[element(NS_DAV, "displayname", "Work")]),
                    Propstat(status=404, props=[element(NS_DAV, "unknown-prop")]),
                ],
            )
        ]
    )
    parsed = parse_xml(tostring(root))
    response_el = parsed.find(DAV_RESPONSE)
    assert response_el is not None
    href_el = response_el.find("{DAV:}href")
    assert href_el is not None
    assert href_el.text == href

    propstats = response_el.findall(DAV_PROPSTAT)
    assert len(propstats) == 2
    statuses = []
    for propstat in propstats:
        status_el = propstat.find(DAV_STATUS)
        assert status_el is not None
        assert status_el.text is not None
        statuses.append(status_el.text)
    assert statuses == ["HTTP/1.1 200 OK", "HTTP/1.1 404 Not Found"]

    first_prop = propstats[0].find(DAV_PROP)
    assert first_prop is not None
    assert first_prop.find(DAV_DISPLAYNAME) is not None
    second_prop = propstats[1].find(DAV_PROP)
    assert second_prop is not None
    assert second_prop.find(qn_dav("unknown-prop")) is not None


def test_xml_response_media_type_and_207() -> None:
    response = multistatus_response([])
    assert isinstance(response, XmlResponse)
    assert response.status_code == 207
    assert response.media_type == "application/xml; charset=utf-8"
    assert "application/xml" in response.headers["content-type"]


def test_dav_route_registers_propfind() -> None:
    router = APIRouter()

    @dav_route(router, "/probe", "PROPFIND")
    async def dummy_propfind() -> Response:
        return Response(status_code=204)

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.request("PROPFIND", "/probe")
    assert response.status_code == 204
