"""CalDAV service discovery: well-known → principal → calendar home."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "C": "urn:ietf:params:xml:ns:caldav",
    "CARD": "urn:ietf:params:xml:ns:carddav",
}

_PROPFIND_DISCOVERY = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
    b' xmlns:CARD="urn:ietf:params:xml:ns:carddav">'
    b"<D:prop>"
    b"<D:current-user-principal/>"
    b"<D:resourcetype/>"
    b"<C:calendar-home-set/>"
    b"<CARD:addressbook-home-set/>"
    b"<D:displayname/>"
    b"<C:calendar-user-address-set/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPFIND_PRINCIPAL = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
    b' xmlns:CARD="urn:ietf:params:xml:ns:carddav">'
    b"<D:prop>"
    b"<C:calendar-home-set/>"
    b"<CARD:addressbook-home-set/>"
    b"<D:displayname/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPFIND_HOME = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:">'
    b"<D:prop>"
    b"<D:resourcetype/>"
    b"<D:displayname/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPFIND_ADDRESS_SET = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    b"<D:prop>"
    b"<C:calendar-user-address-set/>"
    b"</D:prop>"
    b"</D:propfind>"
)


def _propfind(
    client: TestClient,
    url: str,
    headers: dict[str, str],
    body: bytes,
    *,
    depth: str = "0",
) -> Any:
    return client.request(
        "PROPFIND",
        url,
        headers={**headers, "Depth": depth, "Content-Type": "application/xml"},
        content=body,
        follow_redirects=False,
    )


def _tree(response: Any) -> etree._Element:
    return etree.fromstring(response.content)


def _text(el: etree._Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text


def _response_hrefs(tree: etree._Element) -> list[str]:
    return [_text(el) for el in tree.findall("D:response/D:href", NS)]


def test_discovery_chain_well_known_to_calendar(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    principal_href = f"/dav/principals/{username}/"
    home_href = f"/dav/calendars/{username}/"
    calendar_href = f"/dav/calendars/{username}/calendar/"

    well_known = dav_client.request(
        "PROPFIND",
        "/.well-known/caldav",
        headers={"Depth": "0"},
        content=_PROPFIND_DISCOVERY,
        follow_redirects=False,
    )
    assert well_known.status_code == 301
    assert well_known.headers["location"] == "/dav/"

    root = _propfind(dav_client, "/dav/", dav_auth_header, _PROPFIND_DISCOVERY)
    assert root.status_code == 207
    assert root.headers["content-type"].startswith("application/xml")
    root_tree = _tree(root)
    cup = root_tree.find(".//D:current-user-principal/D:href", NS)
    assert _text(cup) == principal_href

    principal = _propfind(dav_client, principal_href, dav_auth_header, _PROPFIND_PRINCIPAL)
    assert principal.status_code == 207
    assert principal.headers["content-type"].startswith("application/xml")
    principal_tree = _tree(principal)
    calendar_home = principal_tree.find(".//C:calendar-home-set/D:href", NS)
    addressbook_home = principal_tree.find(".//CARD:addressbook-home-set/D:href", NS)
    displayname = principal_tree.find(".//D:displayname", NS)
    assert _text(calendar_home) == home_href
    assert _text(addressbook_home) == f"/dav/addressbooks/{username}/"
    assert displayname is not None

    home = _propfind(dav_client, _text(calendar_home), dav_auth_header, _PROPFIND_HOME, depth="1")
    assert home.status_code == 207
    assert home.headers["content-type"].startswith("application/xml")
    hrefs = _response_hrefs(_tree(home))
    assert home_href in hrefs
    assert calendar_href in hrefs
    assert all("/addressbooks/" not in href for href in hrefs)


def test_propfind_principal_calendar_user_address_set(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    principal_href = f"/dav/principals/{username}/"
    response = _propfind(dav_client, principal_href, dav_auth_header, _PROPFIND_ADDRESS_SET)
    assert response.status_code == 207
    assert response.headers["content-type"].startswith("application/xml")
    hrefs = [
        _text(el) for el in _tree(response).findall(".//C:calendar-user-address-set/D:href", NS)
    ]
    assert principal_href in hrefs


def test_propfind_root_depth_infinity_forbidden(
    dav_client: TestClient, dav_auth_header: dict[str, str]
) -> None:
    response = _propfind(
        dav_client, "/dav/", dav_auth_header, _PROPFIND_DISCOVERY, depth="infinity"
    )
    assert response.status_code == 403
    assert b"propfind-finite-depth" in response.content
