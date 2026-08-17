"""CardDAV REPORT: addressbook-multiget / addressbook-query."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.dav.webdav.xml import NS_DAV, localname, parse_xml, qn

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "CARD": "urn:ietf:params:xml:ns:carddav",
}

_VCF_TYPE = "text/vcard; charset=utf-8"
_XML_TYPE = "application/xml; charset=utf-8"

_TINY_PHOTO = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAA"
    "AAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)


def _href() -> str:
    return f"{uuid.uuid4().hex}.vcf"


def _uid() -> str:
    return f"{uuid.uuid4().hex}@meridian.test"


def _vcard(
    *,
    uid: str,
    fn: str,
    email: str | None = None,
    extra: list[str] | None = None,
) -> str:
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"UID:{uid}",
        f"FN:{fn}",
        "TEL;TYPE=CELL:+15550100",
        f"EMAIL:{email or 'ada@example.com'}",
        "NOTE:hi",
        "BDAY:1815-12-10",
        "CATEGORIES:work",
    ]
    if extra:
        lines.extend(extra)
    lines.extend(["END:VCARD", ""])
    return "\r\n".join(lines)


def _put(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    href: str,
    body: str,
) -> None:
    response = client.put(
        f"/dav/addressbooks/{username}/contacts/{href}",
        headers={**auth, "Content-Type": _VCF_TYPE},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code == 201


def _report_raw(client: TestClient, auth: dict[str, str], username: str, body: str) -> Any:
    return client.request(
        "REPORT",
        f"/dav/addressbooks/{username}/contacts/",
        headers={**auth, "Content-Type": _XML_TYPE, "Depth": "1"},
        content=body,
        follow_redirects=False,
    )


def _report(client: TestClient, auth: dict[str, str], username: str, body: str) -> etree._Element:
    response = _report_raw(client, auth, username, body)
    assert response.status_code == 207
    return parse_xml(response.content)


def _multiget_xml(username: str, hrefs: list[str]) -> str:
    href_els = "\n".join(
        f"  <D:href>/dav/addressbooks/{username}/contacts/{name}</D:href>" for name in hrefs
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<CARD:addressbook-multiget xmlns:D="DAV:"'
        ' xmlns:CARD="urn:ietf:params:xml:ns:carddav">\n'
        "  <D:prop><D:getetag/><CARD:address-data/></D:prop>\n"
        f"{href_els}\n"
        "</CARD:addressbook-multiget>\n"
    )


def _query_xml(
    inner_filter: str,
    *,
    address_data: str = "    <CARD:address-data/>\n",
    limit: int | None = None,
) -> str:
    limit_el = ""
    if limit is not None:
        limit_el = f"  <CARD:limit><CARD:nresults>{limit}</CARD:nresults></CARD:limit>\n"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<CARD:addressbook-query xmlns:D="DAV:"'
        ' xmlns:CARD="urn:ietf:params:xml:ns:carddav">\n'
        "  <D:prop>\n"
        "    <D:getetag/>\n"
        f"{address_data}"
        "  </D:prop>\n"
        "  <CARD:filter>\n"
        f"{inner_filter}"
        "  </CARD:filter>\n"
        f"{limit_el}"
        "</CARD:addressbook-query>\n"
    )


def _responses(root: etree._Element) -> list[etree._Element]:
    return [child for child in root if localname(child) == "response"]


def _href_of(response: etree._Element) -> str:
    el = response.find(qn(NS_DAV, "href"))
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _status_codes(response: etree._Element) -> list[int]:
    codes: list[int] = []
    for el in response.iter(qn(NS_DAV, "status")):
        parts = (el.text or "").split()
        if len(parts) >= 2 and parts[1].isdigit():
            codes.append(int(parts[1]))
    return codes


def _address_data(response: etree._Element) -> str:
    for el in response.iter():
        if isinstance(el.tag, str) and localname(el) == "address-data":
            return el.text or ""
    return ""


def test_addressbook_multiget_existing_200_missing_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    live = _href()
    missing = _href()
    uid = _uid()
    _put(dav_client, dav_auth_header, username, live, _vcard(uid=uid, fn="Ada Lovelace"))
    root = _report(
        dav_client,
        dav_auth_header,
        username,
        _multiget_xml(username, [live, missing]),
    )
    by_href = {_href_of(item): item for item in _responses(root)}
    found = by_href.get(f"/dav/addressbooks/{username}/contacts/{live}")
    lost = by_href.get(f"/dav/addressbooks/{username}/contacts/{missing}")
    assert found is not None
    assert 200 in _status_codes(found)
    data = _address_data(found)
    assert uid in data
    assert "BEGIN:VCARD" in data
    assert lost is not None
    assert 404 in _status_codes(lost)


def test_addressbook_query_text_match_fn(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    ada_uid = _uid()
    bob_uid = _uid()
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=ada_uid, fn="Ada Lovelace"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=bob_uid, fn="Bob Builder", email="bob@example.com"),
    )
    extra = (
        '    <CARD:prop-filter name="FN">\n'
        "      <CARD:text-match>Ada</CARD:text-match>\n"
        "    </CARD:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(extra))
    joined = "\n".join(_address_data(item) for item in _responses(root))
    assert ada_uid in joined
    assert bob_uid not in joined
    assert len(_responses(root)) == 1
    assert 200 in _status_codes(_responses(root)[0])


def test_address_data_prop_subset_omits_photo(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    uid = _uid()
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(
            uid=uid,
            fn="Ada Lovelace",
            extra=[f"PHOTO;ENCODING=b;TYPE=JPEG:{_TINY_PHOTO}", "REV:20260817T000000Z"],
        ),
    )
    address_data = (
        "    <CARD:address-data>\n"
        '      <CARD:prop name="UID"/>\n'
        '      <CARD:prop name="FN"/>\n'
        '      <CARD:prop name="REV"/>\n'
        "    </CARD:address-data>\n"
    )
    extra = (
        '    <CARD:prop-filter name="FN">\n'
        "      <CARD:text-match>Ada</CARD:text-match>\n"
        "    </CARD:prop-filter>\n"
    )
    response = _report_raw(
        dav_client, dav_auth_header, username, _query_xml(extra, address_data=address_data)
    )
    assert response.status_code == 207
    assert b"PHOTO" not in response.content
    root = parse_xml(response.content)
    assert len(_responses(root)) == 1
    data = _address_data(_responses(root)[0])
    assert uid in data
    assert "FN:Ada Lovelace" in data.replace("\r\n", "\n")
    assert "PHOTO" not in data
    assert "REV:" in data


def test_nresults_limit_is_507(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    token = uuid.uuid4().hex
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=_uid(), fn=f"Match {token} One"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=_uid(), fn=f"Match {token} Two"),
    )
    extra = (
        '    <CARD:prop-filter name="FN">\n'
        f"      <CARD:text-match>{token}</CARD:text-match>\n"
        "    </CARD:prop-filter>\n"
    )
    response = _report_raw(dav_client, dav_auth_header, username, _query_xml(extra, limit=1))
    assert response.status_code == 507
    assert b"number-of-matches-within-limits" in response.content
    tree = etree.fromstring(response.content)
    assert tree.find(".//CARD:number-of-matches-within-limits", NS) is not None


def test_filter_default_anyof_ors_prop_filters(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    ada_uid = _uid()
    bob_uid = _uid()
    other_uid = _uid()
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=ada_uid, fn="Ada Lovelace"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=bob_uid, fn="Bob Builder", email="bob@example.com"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        _href(),
        _vcard(uid=other_uid, fn="Charlie", email="charlie@example.com"),
    )
    extra = (
        '    <CARD:prop-filter name="FN">\n'
        "      <CARD:text-match>Ada</CARD:text-match>\n"
        "    </CARD:prop-filter>\n"
        '    <CARD:prop-filter name="EMAIL">\n'
        "      <CARD:text-match>bob@example.com</CARD:text-match>\n"
        "    </CARD:prop-filter>\n"
    )
    root = _report(dav_client, dav_auth_header, username, _query_xml(extra))
    joined = "\n".join(_address_data(item) for item in _responses(root))
    assert ada_uid in joined
    assert bob_uid in joined
    assert other_uid not in joined
    assert len(_responses(root)) == 2
