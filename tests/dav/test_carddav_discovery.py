"""CardDAV service discovery: OPTIONS, addressbook home, principal home-set."""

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
    "CS": "http://calendarserver.org/ns/",
}

_PROPFIND_HOME = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav"'
    b' xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop>"
    b"<D:displayname/>"
    b"<D:resourcetype/>"
    b"<CS:getctag/>"
    b"<D:sync-token/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPFIND_PRINCIPAL = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav">'
    b"<D:prop>"
    b"<CARD:addressbook-home-set/>"
    b"<D:displayname/>"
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


def _response_for(tree: etree._Element, href: str) -> etree._Element | None:
    for item in tree.findall("D:response", NS):
        if _text(item.find("D:href", NS)) == href:
            return item
    return None


def test_options_root_dav_header_contains_addressbook(dav_client: TestClient) -> None:
    response = dav_client.request("OPTIONS", "/dav/", follow_redirects=False)
    assert response.status_code == 200
    assert "addressbook" in response.headers["dav"]


def test_well_known_carddav_redirects_to_dav(dav_client: TestClient) -> None:
    response = dav_client.request("PROPFIND", "/.well-known/carddav", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/dav/"


def test_options_addressbook_home_allows_mkcol(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.request(
        "OPTIONS",
        f"/dav/addressbooks/{username}/",
        headers=dav_auth_header,
        follow_redirects=False,
    )
    assert response.status_code == 200
    allow = response.headers["allow"]
    assert "MKCOL" in allow
    assert "PROPFIND" in allow


def test_propfind_addressbook_home_depth_1_lists_contacts(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    home_href = f"/dav/addressbooks/{username}/"
    contacts_href = f"/dav/addressbooks/{username}/contacts/"
    response = _propfind(dav_client, home_href, dav_auth_header, _PROPFIND_HOME, depth="1")
    assert response.status_code == 207
    tree = _tree(response)
    hrefs = _response_hrefs(tree)
    assert contacts_href in hrefs

    contacts = _response_for(tree, contacts_href)
    assert contacts is not None
    assert _text(contacts.find(".//D:displayname", NS)) == "Contacts"
    assert contacts.find(".//D:resourcetype/CARD:addressbook", NS) is not None
    assert contacts.find(".//CS:getctag", NS) is not None
    token = _text(contacts.find(".//D:sync-token", NS))
    assert token.startswith("http://meridian.local/ns/sync/")


def test_principal_addressbook_home_set_href(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    principal_href = f"/dav/principals/{username}/"
    home_href = f"/dav/addressbooks/{username}/"
    response = _propfind(dav_client, principal_href, dav_auth_header, _PROPFIND_PRINCIPAL)
    assert response.status_code == 207
    href = _tree(response).find(".//CARD:addressbook-home-set/D:href", NS)
    assert _text(href) == home_href
