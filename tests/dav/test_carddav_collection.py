"""Address book collection PROPFIND / PROPPATCH / MKCOL / DELETE."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "CARD": "urn:ietf:params:xml:ns:carddav",
    "CS": "http://calendarserver.org/ns/",
}

_PROPFIND_COLLECTION = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav"'
    b' xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop>"
    b"<D:displayname/>"
    b"<D:resourcetype/>"
    b"<CARD:addressbook-description/>"
    b"<CS:getctag/>"
    b"<D:sync-token/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPPATCH_NAME_DESC = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav">'
    b"<D:set><D:prop>"
    b"<D:displayname>People</D:displayname>"
    b"<CARD:addressbook-description>Office roster</CARD:addressbook-description>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_PROPPATCH_PROTECTED = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:set><D:prop>"
    b"<CS:getctag>999</CS:getctag>"
    b"<D:displayname>Hacked</D:displayname>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_MKCOL_EXTENDED = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:mkcol xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav">'
    b"<D:set><D:prop>"
    b"<D:resourcetype>"
    b"<D:collection/>"
    b"<CARD:addressbook/>"
    b"</D:resourcetype>"
    b"<D:displayname>Office</D:displayname>"
    b"</D:prop></D:set>"
    b"</D:mkcol>"
)


def _url(username: str, slug: str = "contacts") -> str:
    return f"/dav/addressbooks/{username}/{slug}/"


def _home(username: str) -> str:
    return f"/dav/addressbooks/{username}/"


def _dav(
    client: TestClient,
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None = None,
    *,
    depth: str | None = None,
) -> Any:
    hdrs = dict(headers)
    if depth is not None:
        hdrs["Depth"] = depth
    if body is not None:
        hdrs["Content-Type"] = "application/xml"
    return client.request(
        method,
        url,
        headers=hdrs,
        content=body,
        follow_redirects=False,
    )


def _tree(response: Any) -> etree._Element:
    return etree.fromstring(response.content)


def _text(el: etree._Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text


def test_proppatch_displayname_and_addressbook_description(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    patched = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_NAME_DESC)
    assert patched.status_code == 207

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    tree = _tree(found)
    assert _text(tree.find(".//D:displayname", NS)) == "People"
    assert _text(tree.find(".//CARD:addressbook-description", NS)) == "Office roster"


def test_extended_mkcol_then_second_is_405(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, "office")
    created = _dav(dav_client, "MKCOL", url, dav_auth_header, _MKCOL_EXTENDED)
    assert created.status_code == 201
    assert created.headers["location"] == url

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    tree = _tree(found)
    assert _text(tree.find(".//D:displayname", NS)) == "Office"
    assert tree.find(".//D:resourcetype/CARD:addressbook", NS) is not None

    again = _dav(dav_client, "MKCOL", url, dav_auth_header, _MKCOL_EXTENDED)
    assert again.status_code == 405


def test_mkcol_on_addressbook_home_is_403(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = _dav(dav_client, "MKCOL", _home(username), dav_auth_header, _MKCOL_EXTENDED)
    assert response.status_code == 403


def test_delete_extra_collection_then_propfind_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, f"gone-{uuid.uuid4().hex}")
    created = _dav(dav_client, "MKCOL", url, dav_auth_header, _MKCOL_EXTENDED)
    assert created.status_code == 201

    deleted = _dav(dav_client, "DELETE", url, dav_auth_header)
    assert deleted.status_code == 204

    missing = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert missing.status_code == 404


def test_proppatch_getctag_forbidden_leaves_displayname(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_PROTECTED)
    assert response.status_code == 403
    assert b"cannot-modify-protected-property" in response.content

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    assert _text(_tree(found).find(".//D:displayname", NS)) == "Contacts"
