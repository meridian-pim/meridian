"""Address book resource GET / PUT / DELETE / PROPFIND."""

from __future__ import annotations

import base64
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from lxml import etree

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "CARD": "urn:ietf:params:xml:ns:carddav",
}

_PROPFIND_COLLECTION = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:">'
    b"<D:prop><D:displayname/><D:getetag/></D:prop>"
    b"</D:propfind>"
)

_X_PROP_NAMES = tuple(f"X-FOO-{index}" for index in range(1, 11))


def _href() -> str:
    return f"{uuid.uuid4().hex}.vcf"


def _uid() -> str:
    return f"{uuid.uuid4().hex}@meridian.test"


def _url(username: str, href: str) -> str:
    return f"/dav/addressbooks/{username}/contacts/{href}"


def _collection_url(username: str) -> str:
    return f"/dav/addressbooks/{username}/contacts/"


def _vcard(
    *,
    uid: str,
    fn: str = "Ada Lovelace",
    extra: list[str] | None = None,
    include_uid: bool = True,
) -> bytes:
    lines = ["BEGIN:VCARD", "VERSION:3.0"]
    if include_uid:
        lines.append(f"UID:{uid}")
    lines.extend(
        [
            f"FN:{fn}",
            "TEL;TYPE=CELL:+15550100",
            "EMAIL:ada@example.com",
            "NOTE:hi",
            "BDAY:1815-12-10",
            "CATEGORIES:work",
        ]
    )
    if extra:
        lines.extend(extra)
    lines.append("END:VCARD")
    return ("\r\n".join(lines) + "\r\n").encode()


def _put(
    client: TestClient,
    url: str,
    auth: dict[str, str],
    body: bytes,
    *,
    content_type: str = "text/vcard",
    extra: dict[str, str] | None = None,
) -> Any:
    headers = {**auth, "Content-Type": content_type, **(extra or {})}
    return client.put(url, content=body, headers=headers, follow_redirects=False)


def _get(client: TestClient, url: str, auth: dict[str, str]) -> Any:
    return client.get(url, headers=auth, follow_redirects=False)


def _tree(response: Any) -> etree._Element:
    return etree.fromstring(response.content)


def _text(el: etree._Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text


def _response_hrefs(tree: etree._Element) -> list[str]:
    return [_text(el) for el in tree.findall("D:response/D:href", NS)]


def test_put_text_vcard_then_get(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    url = _url(username, href)
    created = _put(dav_client, url, dav_auth_header, _vcard(uid=uid, extra=["X-FOO-1:a"]))
    assert created.status_code == 201

    response = _get(dav_client, url, dav_auth_header)
    assert response.status_code == 200
    assert "text/vcard" in response.headers["content-type"]
    assert "version=3.0" in response.headers["content-type"]
    assert f"UID:{uid}" in response.text


def test_put_text_x_vcard_accepted(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    url = _url(username, href)
    created = _put(
        dav_client,
        url,
        dav_auth_header,
        _vcard(uid=uid),
        content_type="text/x-vcard",
    )
    assert created.status_code == 201
    response = _get(dav_client, url, dav_auth_header)
    assert response.status_code == 200
    assert f"UID:{uid}" in response.text


def test_put_text_calendar_to_addressbook_is_415(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, _href())
    response = _put(
        dav_client,
        url,
        dav_auth_header,
        _vcard(uid=_uid()),
        content_type="text/calendar",
    )
    assert response.status_code == 415


def test_put_if_none_match_star_on_existing_is_412(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, _href())
    created = _put(dav_client, url, dav_auth_header, _vcard(uid=_uid()))
    assert created.status_code == 201
    response = _put(
        dav_client,
        url,
        dav_auth_header,
        _vcard(uid=_uid(), fn="Again"),
        extra={"If-None-Match": "*"},
    )
    assert response.status_code == 412


def test_put_if_match_mismatch_is_412(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username, _href())
    created = _put(dav_client, url, dav_auth_header, _vcard(uid=_uid()))
    assert created.status_code == 201
    response = _put(
        dav_client,
        url,
        dav_auth_header,
        _vcard(uid=_uid(), fn="Nope"),
        extra={"If-Match": '"deadbeefdeadbeefdeadbeefdeadbeef"'},
    )
    assert response.status_code == 412


def test_delete_then_get_404_and_propfind_omits_tombstone(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    url = _url(username, href)
    created = _put(dav_client, url, dav_auth_header, _vcard(uid=_uid()))
    assert created.status_code == 201

    deleted = dav_client.delete(url, headers=dav_auth_header, follow_redirects=False)
    assert deleted.status_code == 204

    missing = _get(dav_client, url, dav_auth_header)
    assert missing.status_code == 404

    listed = dav_client.request(
        "PROPFIND",
        _collection_url(username),
        headers={**dav_auth_header, "Depth": "1", "Content-Type": "application/xml"},
        content=_PROPFIND_COLLECTION,
        follow_redirects=False,
    )
    assert listed.status_code == 207
    hrefs = _response_hrefs(_tree(listed))
    assert url not in hrefs
    assert not any(href in item for item in hrefs)


def test_put_large_photo_under_max_resource_size(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    photo = base64.b64encode(b"\xff\xd8" + b"\x00" * (500 * 1024)).decode("ascii")
    body = _vcard(uid=uid, extra=[f"PHOTO;ENCODING=b;TYPE=JPEG:{photo}"])
    created = _put(dav_client, _url(username, href), dav_auth_header, body)
    assert created.status_code == 201
    response = _get(dav_client, _url(username, href), dav_auth_header)
    assert response.status_code == 200
    assert f"UID:{uid}" in response.text
    assert "PHOTO" in response.text


def test_put_two_vcards_is_400(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    body = _vcard(uid=_uid(), fn="One") + _vcard(uid=_uid(), fn="Two")
    response = _put(dav_client, _url(username, _href()), dav_auth_header, body)
    assert response.status_code == 400


def test_put_missing_uid_is_400(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    body = _vcard(uid="unused", include_uid=False)
    response = _put(dav_client, _url(username, _href()), dav_auth_header, body)
    assert response.status_code == 400


def test_put_preserves_ten_x_props_after_fn_change(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    url = _url(username, href)
    extras = [f"{name}:{chr(ord('a') + index)}" for index, name in enumerate(_X_PROP_NAMES)]
    created = _put(dav_client, url, dav_auth_header, _vcard(uid=uid, extra=extras))
    assert created.status_code == 201

    first = _get(dav_client, url, dav_auth_header)
    assert first.status_code == 200
    for name in _X_PROP_NAMES:
        assert name in first.text

    updated = _put(
        dav_client,
        url,
        dav_auth_header,
        _vcard(uid=uid, fn="Ada King", extra=extras),
        extra={"If-Match": created.headers["etag"]},
    )
    assert updated.status_code == 204

    second = _get(dav_client, url, dav_auth_header)
    assert second.status_code == 200
    assert "FN:Ada King" in second.text
    for name in _X_PROP_NAMES:
        assert name in second.text
