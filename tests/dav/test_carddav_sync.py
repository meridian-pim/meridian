"""CardDAV REPORT: DAV:sync-collection against the default address book."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.dav.webdav.xml import NS_DAV, localname, parse_xml, qn

pytestmark = pytest.mark.dav

_VCF_TYPE = "text/vcard; charset=utf-8"
_XML_TYPE = "application/xml; charset=utf-8"


def _href() -> str:
    return f"{uuid.uuid4().hex}.vcf"


def _uid() -> str:
    return f"{uuid.uuid4().hex}@meridian.test"


def _vcard(*, uid: str, fn: str) -> str:
    return "\r\n".join(
        [
            "BEGIN:VCARD",
            "VERSION:3.0",
            f"UID:{uid}",
            f"FN:{fn}",
            "TEL;TYPE=CELL:+15550100",
            "EMAIL:ada@example.com",
            "NOTE:hi",
            "BDAY:1815-12-10",
            "CATEGORIES:work",
            "X-FOO-1:a",
            "END:VCARD",
            "",
        ]
    )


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
    assert response.status_code in {201, 204}


def _delete(client: TestClient, auth: dict[str, str], username: str, href: str) -> None:
    response = client.delete(
        f"/dav/addressbooks/{username}/contacts/{href}",
        headers=auth,
        follow_redirects=False,
    )
    assert response.status_code == 204


def _sync_xml(token: str | None) -> str:
    token_el = "<D:sync-token/>" if token is None else f"<D:sync-token>{token}</D:sync-token>"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<D:sync-collection xmlns:D="DAV:" xmlns:CARD="urn:ietf:params:xml:ns:carddav">\n'
        f"  {token_el}\n"
        "  <D:sync-level>1</D:sync-level>\n"
        "  <D:prop><D:getetag/><CARD:address-data/></D:prop>\n"
        "</D:sync-collection>\n"
    )


def _report(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    body: str,
    *,
    expected: int = 207,
) -> etree._Element | None:
    response = client.request(
        "REPORT",
        f"/dav/addressbooks/{username}/contacts/",
        headers={**auth, "Content-Type": _XML_TYPE, "Depth": "1"},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code == expected
    if expected != 207:
        return None
    return parse_xml(response.content)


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


def _sync_token(root: etree._Element) -> str:
    el = root.find(qn(NS_DAV, "sync-token"))
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _token_seq(token: str) -> int:
    _, _, rest = token.partition("/ns/sync/")
    parts = rest.split("/")
    if len(parts) < 2:
        raise AssertionError(f"malformed sync-token: {token}")
    return int(parts[1])


def test_initial_empty_token_returns_live_and_token(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href_a = _href()
    href_b = _href()
    _put(dav_client, dav_auth_header, username, href_a, _vcard(uid=_uid(), fn="Ada"))
    _put(dav_client, dav_auth_header, username, href_b, _vcard(uid=_uid(), fn="Bob"))
    root = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert root is not None
    hrefs = {_href_of(item) for item in _responses(root)}
    assert f"/dav/addressbooks/{username}/contacts/{href_a}" in hrefs
    assert f"/dav/addressbooks/{username}/contacts/{href_b}" in hrefs
    token = _sync_token(root)
    assert token.startswith("http://meridian.local/ns/sync/")
    assert _token_seq(token) >= 2


def test_create_update_delete_same_href_collapses_to_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    baseline = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert baseline is not None
    token = _sync_token(baseline)
    _put(dav_client, dav_auth_header, username, href, _vcard(uid=uid, fn="created"))
    _put(dav_client, dav_auth_header, username, href, _vcard(uid=uid, fn="updated"))
    _delete(dav_client, dav_auth_header, username, href)
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    responses = _responses(root)
    assert len(responses) == 1
    assert _href_of(responses[0]).endswith(f"/{href}")
    assert 404 in _status_codes(responses[0])


def test_idempotent_put_does_not_bump_token(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    body = _vcard(uid=_uid(), fn="Same")
    _put(dav_client, dav_auth_header, username, href, body)
    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    token = _sync_token(after_create)
    _put(dav_client, dav_auth_header, username, href, body)
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    assert _responses(root) == []
    assert _sync_token(root) == token


def test_offline_client_sees_delete_as_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    _put(dav_client, dav_auth_header, username, href, _vcard(uid=_uid(), fn="Gone"))
    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    token = _sync_token(after_create)
    hrefs = {_href_of(item) for item in _responses(after_create)}
    assert f"/dav/addressbooks/{username}/contacts/{href}" in hrefs
    _delete(dav_client, dav_auth_header, username, href)
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    responses = _responses(root)
    assert len(responses) == 1
    assert _href_of(responses[0]).endswith(f"/{href}")
    assert 404 in _status_codes(responses[0])
