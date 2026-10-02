"""Highlights 日历只读约束与 sync-collection。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.dav.webdav.xml import NS_DAV, localname, parse_xml, qn
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.highlights.rules import highlight_href, highlight_uid
from meridian.domain.highlights.service import HighlightsService
from meridian.domain.overlay.synthesize import overlay_add_href
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.users.service import UserService

pytestmark = pytest.mark.dav

NS = {
    "D": "DAV:",
    "C": "urn:ietf:params:xml:ns:caldav",
    "A": "http://apple.com/ns/ical/",
    "CS": "http://calendarserver.org/ns/",
}

_CONTACT_UID = "alice-hl"
_CONTACT_HREF = "alice.vcf"
_ICS_TYPE = "text/calendar"
_VCF_TYPE = "text/vcard"
_XML_TYPE = "application/xml; charset=utf-8"
_FROZEN = datetime(2026, 8, 17, 10, 45, tzinfo=ZoneInfo("Asia/Shanghai"))

_PROPFIND_COLLECTION = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
    b' xmlns:A="http://apple.com/ns/ical/" xmlns:CS="http://calendarserver.org/ns/">'
    b"<D:prop>"
    b"<D:displayname/>"
    b"<D:resourcetype/>"
    b"<CS:getctag/>"
    b"<D:sync-token/>"
    b"<A:calendar-color/>"
    b"</D:prop>"
    b"</D:propfind>"
)

_PROPFIND_PRIVILEGE = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:">'
    b"<D:prop><D:current-user-privilege-set/></D:prop>"
    b"</D:propfind>"
)

_PROPPATCH_COLOR = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:A="http://apple.com/ns/ical/">'
    b"<D:set><D:prop>"
    b"<A:calendar-color>#112233</A:calendar-color>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_PROPPATCH_DISPLAYNAME = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propertyupdate xmlns:D="DAV:">'
    b"<D:set><D:prop>"
    b"<D:displayname>Hack</D:displayname>"
    b"</D:prop></D:set>"
    b"</D:propertyupdate>"
)

_VEVENT = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:evil@meridian.test\r\n"
    "DTSTART:20260901T010000Z\r\n"
    "DTEND:20260901T020000Z\r\n"
    "SUMMARY:evil\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)

_VCARD_BDAY = "\r\n".join(
    [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"UID:{_CONTACT_UID}",
        "FN:Alice",
        "N:Alice;;;;",
        "BDAY:2010-08-17",
        "END:VCARD",
        "",
    ]
)


def _url(username: str) -> str:
    return f"/dav/calendars/{username}/highlights/"


def _event_href(username: str, *, year: int = 2026) -> str:
    href = highlight_href(highlight_uid(kind="birthday", contact_uid=_CONTACT_UID, year=year))
    return f"/dav/calendars/{username}/highlights/{href}"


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


def _privilege_names(privset: etree._Element) -> set[str]:
    return {etree.QName(priv[0]).localname for priv in privset if len(priv)}


def _vcard_url(username: str, href: str = _CONTACT_HREF) -> str:
    return f"/dav/addressbooks/{username}/contacts/{href}"


def _put_vcard(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    body: str = _VCARD_BDAY,
    href: str = _CONTACT_HREF,
) -> None:
    response = client.put(
        _vcard_url(username, href),
        headers={**auth, "Content-Type": _VCF_TYPE},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code in {201, 204}


def _delete_vcard(
    client: TestClient,
    auth: dict[str, str],
    username: str,
    href: str = _CONTACT_HREF,
) -> None:
    response = client.delete(
        _vcard_url(username, href),
        headers=auth,
        follow_redirects=False,
    )
    assert response.status_code == 204


def _sync_xml(
    token: str | None,
    *,
    limit: int | None = None,
) -> str:
    token_el = "<D:sync-token/>" if token is None else f"<D:sync-token>{token}</D:sync-token>"
    limit_el = ""
    if limit is not None:
        limit_el = f"  <D:limit><D:nresults>{limit}</D:nresults></D:limit>\n"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<D:sync-collection xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
        f"  {token_el}\n"
        "  <D:sync-level>1</D:sync-level>\n"
        f"{limit_el}"
        "  <D:prop><D:getetag/><C:calendar-data/></D:prop>\n"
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
        _url(username),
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


def _href(response: etree._Element) -> str:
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


async def _reconcile_contact(
    settings: Settings,
    username: str,
    *,
    contact_uid: str | None = None,
    contact_id: int | None = None,
) -> int:
    clock = FrozenClock(_FROZEN)
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            if contact_id is None:
                user = await UserService().get_by_username(session, username)
                collection = await CollectionService().get_by_slug(
                    session, user.id, "addressbook", "contacts"
                )
                contact = await ResourceRepository().get_live_by_uid(
                    session, collection.id, contact_uid or _CONTACT_UID
                )
                assert contact is not None
                contact_id = contact.id
            await HighlightsService(RuntimeSettings.defaults(), clock=clock).reconcile_contact(
                session, contact_id
            )
            return contact_id
    finally:
        await engine.dispose()


def test_propfind_highlights_collection_depth_0(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPFIND", url, dav_auth_header, depth="0")
    assert response.status_code == 207
    tree = _tree(response)
    assert _text(tree.find(".//D:displayname", NS)) == "Highlights"
    assert tree.find(".//D:resourcetype/C:calendar", NS) is not None


def test_put_event_goes_to_overlay(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.put(
        f"/dav/calendars/{username}/highlights/evil.ics",
        headers={**dav_auth_header, "Content-Type": _ICS_TYPE},
        content=_VEVENT,
        follow_redirects=False,
    )
    assert response.status_code in {201, 204}
    canonical = overlay_add_href("evil@meridian.test")
    fetched = dav_client.get(
        f"/dav/calendars/{username}/highlights/{canonical}",
        headers=dav_auth_header,
        follow_redirects=False,
    )
    assert fetched.status_code == 200
    assert b"SUMMARY:evil" in fetched.content


def test_mkcalendar_reserved_highlights_slug_conflict(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    response = dav_client.request(
        "MKCALENDAR",
        f"/dav/calendars/{username}/highlights/",
        headers=dav_auth_header,
        follow_redirects=False,
    )
    assert response.status_code == 405


async def test_delete_event_hides_via_overlay(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    """覆盖后视图 DELETE = hide；整 UID hide 后 GET 404，原文仍留在库里。"""
    username, _password = dav_account
    _put_vcard(dav_client, dav_auth_header, username)
    await _reconcile_contact(integration_settings, username, contact_uid=_CONTACT_UID)
    href = _event_href(username)
    found = dav_client.get(href, headers=dav_auth_header, follow_redirects=False)
    assert found.status_code == 200
    deleted = dav_client.delete(href, headers=dav_auth_header, follow_redirects=False)
    assert deleted.status_code == 204
    still = dav_client.get(href, headers=dav_auth_header, follow_redirects=False)
    assert still.status_code == 404

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, username)
            coll = await CollectionService().get_by_slug(session, user.id, "calendar", "highlights")
            uid = highlight_uid(kind="birthday", contact_uid=_CONTACT_UID, year=2026)
            rows = await ResourceRepository().list_live(session, coll.id)
            match = next((row for row in rows if str(row.uid or "") == uid), None)
            assert match is not None
            assert match.deleted_at is None
            assert match.raw_data
    finally:
        await engine.dispose()


def test_proppatch_calendar_color_succeeds(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    patched = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_COLOR)
    assert patched.status_code == 207

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    tree = _tree(found)
    assert _text(tree.find(".//A:calendar-color", NS)) == "#112233"
    assert _text(tree.find(".//D:displayname", NS)) == "Highlights"


def test_proppatch_displayname_forbidden(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPPATCH", url, dav_auth_header, _PROPPATCH_DISPLAYNAME)
    assert response.status_code == 403

    found = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_COLLECTION, depth="0")
    assert found.status_code == 207
    assert _text(_tree(found).find(".//D:displayname", NS)) == "Highlights"


def test_privilege_set_overlay_view_includes_write_content(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    url = _url(username)
    response = _dav(dav_client, "PROPFIND", url, dav_auth_header, _PROPFIND_PRIVILEGE, depth="0")
    assert response.status_code == 207
    privset = _tree(response).find(".//D:current-user-privilege-set", NS)
    assert privset is not None
    names = _privilege_names(privset)
    assert "read" in names
    assert "write-content" in names
    assert "write" in names


async def test_sync_collection_sees_hard_delete(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    _put_vcard(dav_client, dav_auth_header, username)
    contact_id = await _reconcile_contact(integration_settings, username, contact_uid=_CONTACT_UID)

    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    hrefs = {_href(item) for item in _responses(after_create)}
    expected = _event_href(username)
    assert expected in hrefs
    token = _sync_token(after_create)
    assert token.startswith("http://meridian.local/ns/sync/")

    _delete_vcard(dav_client, dav_auth_header, username)
    await _reconcile_contact(integration_settings, username, contact_id=contact_id)

    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    deleted = {_href(item) for item in _responses(root) if 404 in _status_codes(item)}
    assert expected in deleted
    assert hrefs <= deleted
