"""Calendar resource GET / HEAD / PUT / DELETE / PROPFIND."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.dav.webdav.xml import NS_DAV, parse_xml, qn

pytestmark = pytest.mark.dav

VEVENT = (
    b"BEGIN:VCALENDAR\n"
    b"VERSION:2.0\n"
    b"BEGIN:VEVENT\n"
    b"UID:res-1@meridian.test\n"
    b"DTSTART:20260901T010000Z\n"
    b"DTEND:20260901T020000Z\n"
    b"SUMMARY:hello\n"
    b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC\n"
    b"END:VEVENT\n"
    b"END:VCALENDAR\n"
)

VTODO = (
    b"BEGIN:VCALENDAR\n"
    b"VERSION:2.0\n"
    b"BEGIN:VTODO\n"
    b"UID:todo-1@meridian.test\n"
    b"DTSTART:20260901T010000Z\n"
    b"DUE:20260901T180000Z\n"
    b"SUMMARY:task\n"
    b"END:VTODO\n"
    b"END:VCALENDAR\n"
)

_PROPFIND_GETETAG = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:"><D:prop><D:getetag/></D:prop></D:propfind>'
)


def _url(username: str, href: str) -> str:
    return f"/dav/calendars/{username}/calendar/{href}"


def _put(
    client: TestClient,
    username: str,
    auth: dict[str, str],
    href: str,
    body: bytes,
    extra: dict[str, str] | None = None,
) -> Any:
    headers = {**auth, "Content-Type": "text/calendar", **(extra or {})}
    return client.put(_url(username, href), content=body, headers=headers)


def _vevent(*, summary: str = "hello") -> bytes:
    return VEVENT.replace(b"SUMMARY:hello", f"SUMMARY:{summary}".encode())


def test_put_new_then_get_preserves_x_apple_and_uid(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    assert created.status_code == 201
    etag = created.headers["etag"]
    assert etag

    response = dav_client.get(_url(username, "foo.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in response.text
    assert "UID:res-1@meridian.test" in response.text
    content_type = response.headers["content-type"]
    assert "text/calendar" in content_type
    assert "component=VEVENT" in content_type
    assert response.headers["etag"] == etag


def test_head_matches_get_etag_empty_body(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    got = dav_client.get(_url(username, "foo.ics"), headers=dav_auth_header)
    head = dav_client.head(_url(username, "foo.ics"), headers=dav_auth_header)
    assert head.status_code == 200
    assert head.headers["etag"] == got.headers["etag"]
    assert head.content == b""


def test_get_if_none_match_returns_304(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    etag = created.headers["etag"]
    response = dav_client.get(
        _url(username, "foo.ics"),
        headers={**dav_auth_header, "If-None-Match": etag},
    )
    assert response.status_code == 304
    assert response.headers["etag"] == etag
    assert response.content == b""


def test_put_update_with_if_match(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    etag = created.headers["etag"]
    updated = _put(
        dav_client,
        username,
        dav_auth_header,
        "foo.ics",
        _vevent(summary="updated"),
        extra={"If-Match": etag},
    )
    assert updated.status_code == 204
    assert updated.headers["etag"] != etag
    response = dav_client.get(_url(username, "foo.ics"), headers=dav_auth_header)
    assert "SUMMARY:updated" in response.text


def test_put_wrong_if_match_returns_412(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    response = _put(
        dav_client,
        username,
        dav_auth_header,
        "foo.ics",
        _vevent(summary="nope"),
        extra={"If-Match": '"deadbeefdeadbeefdeadbeefdeadbeef"'},
    )
    assert response.status_code == 412


def test_put_if_none_match_star_on_existing_returns_412(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    response = _put(
        dav_client,
        username,
        dav_auth_header,
        "foo.ics",
        _vevent(summary="again"),
        extra={"If-None-Match": "*"},
    )
    assert response.status_code == 412


def test_put_wrong_content_type_returns_415(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.put(
        _url(username, "foo.ics"),
        content=b'{"no":"calendar"}',
        headers={**dav_auth_header, "Content-Type": "application/json"},
    )
    assert response.status_code == 415


def test_put_vtodo_get_component(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "todo.ics", VTODO)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "todo.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    assert "component=VTODO" in response.headers["content-type"]


def test_delete_with_if_match(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    deleted = dav_client.delete(
        _url(username, "foo.ics"),
        headers={**dav_auth_header, "If-Match": created.headers["etag"]},
    )
    assert deleted.status_code == 204
    response = dav_client.get(_url(username, "foo.ics"), headers=dav_auth_header)
    assert response.status_code == 404


def test_put_keeps_client_chosen_filename(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "my-event.ics", VEVENT)
    assert created.status_code == 201
    response = dav_client.get(_url(username, "my-event.ics"), headers=dav_auth_header)
    assert response.status_code == 200
    assert "UID:res-1@meridian.test" in response.text


def test_propfind_resource_returns_getetag(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    created = _put(dav_client, username, dav_auth_header, "foo.ics", VEVENT)
    response = dav_client.request(
        "PROPFIND",
        _url(username, "foo.ics"),
        headers={**dav_auth_header, "Depth": "0"},
        content=_PROPFIND_GETETAG,
    )
    assert response.status_code == 207
    root = parse_xml(response.content)
    etag_el = root.find(f".//{qn(NS_DAV, 'getetag')}")
    assert etag_el is not None
    assert etag_el.text == created.headers["etag"]
