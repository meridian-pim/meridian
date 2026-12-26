"""CalDAV REPORT：DAV:sync-collection（RFC 6578）。"""

from __future__ import annotations

import asyncio

import httpx2
import pytest
from fastapi.testclient import TestClient
from lxml import etree

from meridian.core.config import Settings
from meridian.dav.webdav.xml import NS_CS, NS_DAV, localname, parse_xml, qn
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.collections.service import CollectionService
from meridian.domain.users.service import UserService

pytestmark = pytest.mark.dav

_ICS_TYPE = "text/calendar; charset=utf-8"
_XML_TYPE = "application/xml; charset=utf-8"


def _vevent(*, uid: str, dtstart: str, dtend: str, summary: str | None = None) -> str:
    title = summary if summary is not None else uid
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Meridian//test//EN",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dtstart}",
            f"DTEND:{dtend}",
            f"SUMMARY:{title}",
            "END:VEVENT",
            "END:VCALENDAR",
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
        f"/dav/calendars/{username}/calendar/{href}",
        headers={**auth, "Content-Type": _ICS_TYPE},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code in {201, 204}


def _delete(client: TestClient, auth: dict[str, str], username: str, href: str) -> None:
    response = client.delete(
        f"/dav/calendars/{username}/calendar/{href}",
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
        f"/dav/calendars/{username}/calendar/",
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


def _token_seq(token: str) -> int:
    _, _, rest = token.partition("/ns/sync/")
    parts = rest.split("/")
    if len(parts) < 2:
        raise AssertionError(f"malformed sync-token: {token}")
    return int(parts[1])


def test_overlay_removal_invalidates_sync_token_when_another_row_is_newer(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    """删除非最大版本覆盖行后，旧的 DAV 同步令牌必须失效。"""
    from tests.integration.test_api_events import _seed_external_event

    from meridian.db.models.collection import DavCollection
    from meridian.db.models.resource import DavResource
    from meridian.domain.overlay.service import OverlayService

    username, _ = dav_account

    async def user_id() -> int:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                return (await UserService().get_by_username(session, username)).id
        finally:
            await engine.dispose()

    owner = asyncio.run(user_id())
    collection_id, event_id, task_id = _seed_external_event(integration_settings, owner)

    async def change(clear: bool) -> str:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                collection = await session.get(DavCollection, collection_id)
                event = await session.get(DavResource, event_id)
                task = await session.get(DavResource, task_id)
                assert collection and event and task and event.uid and task.uid
                service = OverlayService()
                if clear:
                    await service.clear_selected(
                        session,
                        owner,
                        collection_id=collection_id,
                        uid=event.uid,
                        component_type="VEVENT",
                        scope="all",
                        recurrence_id=None,
                        range_start=None,
                        fields=None,
                    )
                else:
                    await service.hide(session, owner, collection_id=collection_id, uid=event.uid)
                    await service.hide(session, owner, collection_id=collection_id, uid=task.uid)
                return collection.slug
        finally:
            await engine.dispose()

    slug = asyncio.run(change(False))
    url = f"/dav/calendars/{username}/{slug}/"

    def report(token: str | None) -> httpx2.Response:
        return dav_client.request(
            "REPORT",
            url,
            headers={**dav_auth_header, "Content-Type": _XML_TYPE, "Depth": "1"},
            content=_sync_xml(token),
        )

    initial = report(None)
    assert initial.status_code == 207, initial.text
    token = _sync_token(parse_xml(initial.content))
    asyncio.run(change(True))
    response = report(token)
    assert response.status_code == 403, response.text
    assert b"valid-sync-token" in response.content


def test_initial_empty_token_returns_live_and_token(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "a.ics",
        _vevent(uid="a@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "b.ics",
        _vevent(uid="b@meridian.test", dtstart="20260901T100000Z", dtend="20260901T110000Z"),
    )
    root = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert root is not None
    hrefs = {_href(item) for item in _responses(root)}
    assert f"/dav/calendars/{username}/calendar/a.ics" in hrefs
    assert f"/dav/calendars/{username}/calendar/b.ics" in hrefs
    token = _sync_token(root)
    assert token.startswith("http://meridian.local/ns/sync/")
    assert _token_seq(token) >= 2


def test_create_update_delete_same_href_collapses_to_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    baseline = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert baseline is not None
    token = _sync_token(baseline)
    _put(
        dav_client,
        dav_auth_header,
        username,
        "same.ics",
        _vevent(
            uid="same@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="created",
        ),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "same.ics",
        _vevent(
            uid="same@meridian.test",
            dtstart="20260801T100000Z",
            dtend="20260801T110000Z",
            summary="updated",
        ),
    )
    _delete(dav_client, dav_auth_header, username, "same.ics")
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    responses = _responses(root)
    assert len(responses) == 1
    assert _href(responses[0]).endswith("/same.ics")
    assert 404 in _status_codes(responses[0])


def test_offline_client_sees_delete_as_404(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "gone.ics",
        _vevent(uid="gone@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    token = _sync_token(after_create)
    hrefs = {_href(item) for item in _responses(after_create)}
    assert f"/dav/calendars/{username}/calendar/gone.ics" in hrefs
    _delete(dav_client, dav_auth_header, username, "gone.ics")
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    responses = _responses(root)
    assert len(responses) == 1
    assert _href(responses[0]).endswith("/gone.ics")
    assert 404 in _status_codes(responses[0])


def test_idempotent_put_does_not_bump_token(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    body = _vevent(uid="idemp@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z")
    _put(dav_client, dav_auth_header, username, "idemp.ics", body)
    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    token = _sync_token(after_create)
    _put(dav_client, dav_auth_header, username, "idemp.ics", body)
    root = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert root is not None
    assert _responses(root) == []
    assert _sync_token(root) == token


async def test_expired_sync_token_is_403_then_initial_recovers(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "exp.ics",
        _vevent(uid="exp@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    after_create = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert after_create is not None
    token = _sync_token(after_create)
    seq = _token_seq(token)

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().get_by_slug(
                session, user.id, "calendar", "calendar"
            )
            collection.min_valid_seq = seq + 1
    finally:
        await engine.dispose()

    response = dav_client.request(
        "REPORT",
        f"/dav/calendars/{username}/calendar/",
        headers={**dav_auth_header, "Content-Type": _XML_TYPE, "Depth": "1"},
        content=_sync_xml(token),
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert b"valid-sync-token" in response.content

    recovered = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert recovered is not None
    hrefs = {_href(item) for item in _responses(recovered)}
    assert f"/dav/calendars/{username}/calendar/exp.ics" in hrefs
    assert _sync_token(recovered)


def test_limit_truncates_then_continues(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    baseline = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert baseline is not None
    token = _sync_token(baseline)
    _put(
        dav_client,
        dav_auth_header,
        username,
        "one.ics",
        _vevent(uid="one@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "two.ics",
        _vevent(uid="two@meridian.test", dtstart="20260802T100000Z", dtend="20260802T110000Z"),
    )
    first = _report(dav_client, dav_auth_header, username, _sync_xml(token, limit=1))
    assert first is not None
    first_responses = _responses(first)
    assert len(first_responses) == 1
    assert first.find(qn(NS_DAV, "number-of-matches-within-limits")) is not None
    mid = _sync_token(first)
    assert mid != token

    second = _report(dav_client, dav_auth_header, username, _sync_xml(mid))
    assert second is not None
    second_responses = _responses(second)
    assert len(second_responses) == 1
    assert second.find(qn(NS_DAV, "number-of-matches-within-limits")) is None
    first_href = _href(first_responses[0])
    second_href = _href(second_responses[0])
    assert {first_href, second_href} == {
        f"/dav/calendars/{username}/calendar/one.ics",
        f"/dav/calendars/{username}/calendar/two.ics",
    }


def test_initial_sync_limit_paginates_live_members(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "a.ics",
        _vevent(uid="a@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    _put(
        dav_client,
        dav_auth_header,
        username,
        "b.ics",
        _vevent(uid="b@meridian.test", dtstart="20260802T100000Z", dtend="20260802T110000Z"),
    )
    first = _report(dav_client, dav_auth_header, username, _sync_xml(None, limit=1))
    assert first is not None
    first_responses = _responses(first)
    assert len(first_responses) == 1
    assert first.find(qn(NS_DAV, "number-of-matches-within-limits")) is not None
    mid = _sync_token(first)
    assert "/after/" in mid

    second = _report(dav_client, dav_auth_header, username, _sync_xml(mid))
    assert second is not None
    second_responses = _responses(second)
    assert len(second_responses) == 1
    assert second.find(qn(NS_DAV, "number-of-matches-within-limits")) is None
    hrefs = {_href(first_responses[0]), _href(second_responses[0])}
    assert hrefs == {
        f"/dav/calendars/{username}/calendar/a.ics",
        f"/dav/calendars/{username}/calendar/b.ics",
    }
    assert "/after/" not in _sync_token(second)


def test_getctag_equals_sync_token_seq(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    _put(
        dav_client,
        dav_auth_header,
        username,
        "ctag.ics",
        _vevent(uid="ctag@meridian.test", dtstart="20260801T100000Z", dtend="20260801T110000Z"),
    )
    body = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<D:propfind xmlns:D="DAV:" xmlns:CS="http://calendarserver.org/ns/">\n'
        "  <D:prop><CS:getctag/><D:sync-token/></D:prop>\n"
        "</D:propfind>\n"
    )
    response = dav_client.request(
        "PROPFIND",
        f"/dav/calendars/{username}/calendar/",
        headers={**dav_auth_header, "Content-Type": _XML_TYPE, "Depth": "0"},
        content=body,
        follow_redirects=False,
    )
    assert response.status_code == 207
    tree = parse_xml(response.content)
    ctag_el = tree.find(f".//{qn(NS_CS, 'getctag')}")
    token_el = tree.find(f".//{qn(NS_DAV, 'sync-token')}")
    assert ctag_el is not None and ctag_el.text is not None
    assert token_el is not None and token_el.text is not None
    token = token_el.text.strip()
    assert ctag_el.text.strip() == str(_token_seq(token))

    report = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert report is not None
    assert str(_token_seq(_sync_token(report))) == ctag_el.text.strip()


def test_no_changes_incremental_empty_same_token(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    first = _report(dav_client, dav_auth_header, username, _sync_xml(None))
    assert first is not None
    token = _sync_token(first)
    second = _report(dav_client, dav_auth_header, username, _sync_xml(token))
    assert second is not None
    assert _responses(second) == []
    assert _sync_token(second) == token
