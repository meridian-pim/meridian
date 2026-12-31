"""个人访问令牌的宿主路由权限及关联数据边界。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.api.v1.typed_resources import lock_owned_resource
from meridian.core.config import Settings
from meridian.core.errors import NotFoundError
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from tests.integration.conftest import csrf_headers, login

pytestmark = pytest.mark.integration

_EVENTS = "/api/v1/events"
_TASKS = "/api/v1/tasks"
_CONTACTS = "/api/v1/contacts"
_TIME = "/api/v1/time-records"
_CALENDARS = "/api/v1/calendars"
_ADDRESSBOOKS = "/api/v1/addressbooks"
_WINDOW = {"start": "2026-09-07T00:00:00Z", "end": "2026-09-08T00:00:00Z"}


def _issue(client: TestClient, *scopes: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/me/plugin-api-tokens",
        headers=csrf_headers(client),
        json={"label": "integration", "scopes": list(scopes)},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _collection(client: TestClient, path: str) -> int:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return int(next(row["id"] for row in response.json()["items"] if row["writable"]))


def _event_data(calendar_id: int) -> dict[str, str | int]:
    return {
        "calendar_id": calendar_id,
        "summary": "Private meeting",
        "dtstart": "2026-09-07T09:00:00Z",
        "dtend": "2026-09-07T10:00:00Z",
        "time_type": "utc",
    }


def test_pat_authority_does_not_fall_back_to_a_session(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    csrf = login(api_client, api_account)
    calendar = _collection(api_client, _CALENDARS)
    read = _issue(api_client, "host:calendar.read")
    write = _issue(api_client, "host:calendar.write")
    delete = _issue(api_client, "host:calendar.delete")
    directory = _issue(api_client, "host:calendar.read", "host:tasks.read")
    event_data = {**_event_data(calendar), "rrule": "FREQ=DAILY;COUNT=2"}

    assert api_client.post(_EVENTS, json=event_data).status_code == 403
    assert api_client.post(_EVENTS, headers={**csrf, **read}, json=event_data).status_code == 401
    assert api_client.get("/api/v1/auth/me", headers=write).status_code == 401
    assert api_client.get("/api/v1/widget/today", headers=write).status_code == 401
    assert (
        api_client.get(_CALENDARS, headers={"Authorization": "Basic cHJveHk6dGVzdA=="}).status_code
        == 200
    )
    api_client.cookies.clear()

    assert api_client.get(_CALENDARS, headers=read).status_code == 403
    assert api_client.get(_CALENDARS, headers=directory).status_code == 200
    assert api_client.post(_CALENDARS, headers=directory, json={"name": "new"}).status_code == 401
    assert api_client.post(_EVENTS, headers=read, json=event_data).status_code == 403
    assert api_client.get(_TASKS, headers=read).status_code == 403
    assert api_client.get(_EVENTS, headers=write, params=_WINDOW).status_code == 403

    created = api_client.post(
        _EVENTS,
        headers={**write, "User-Agent": f"unsafe {write['Authorization']}"},
        json=event_data,
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    path = f"{_EVENTS}/{resource_id}"
    assert api_client.get(path, headers=read).status_code == 200
    occurrence = api_client.get(f"{path}/occurrences", headers=read, params=_WINDOW)
    assert occurrence.status_code == 200, occurrence.text
    recurrence_id = occurrence.json()["items"][0]["recurrence_id"]
    instance = {"scope": "this", "recurrence_id": recurrence_id}
    assert api_client.delete(path, headers=write, params=instance).status_code == 403
    assert api_client.delete(path, headers=delete, params=instance).status_code == 200
    assert (
        api_client.post(f"{path}/copy", params={"to": calendar}, headers=write).status_code == 403
    )
    assert api_client.post(f"{path}/overlay/clear", headers=write).status_code == 401
    assert api_client.get(f"/api/v1/history/event/{resource_id}", headers=read).status_code == 401
    assert api_client.delete(path, headers=delete).status_code == 204

    login(api_client, api_account)
    history = api_client.get(f"/api/v1/history/event/{resource_id}")
    assert history.status_code == 200, history.text
    created_version = next(row for row in history.json()["items"] if row["change_type"] == "create")
    assert created_version["client_info"] is None


def test_pat_checks_owner_type_scope_and_move_destination(
    api_client: TestClient, api_account: tuple[str, str], other_api_account: tuple[str, str]
) -> None:
    other_csrf = login(api_client, other_api_account)
    other_calendar = _collection(api_client, _CALENDARS)
    other_addressbook = _collection(api_client, _ADDRESSBOOKS)
    other_event = api_client.post(_EVENTS, headers=other_csrf, json=_event_data(other_calendar))
    assert other_event.status_code == 201, other_event.text
    other_resource = other_event.json()
    other_contact = api_client.post(
        _CONTACTS, headers=other_csrf, json={"addressbook_id": other_addressbook, "fn": "Owner"}
    )
    assert other_contact.status_code == 201, other_contact.text
    api_client.cookies.clear()

    csrf = login(api_client, api_account)
    calendar = _collection(api_client, _CALENDARS)
    created = api_client.post(_CALENDARS, headers=csrf, json={"name": "Move destination"})
    assert created.status_code == 201, created.text
    destination = created.json()["id"]
    all_event = _issue(
        api_client, "host:calendar.read", "host:calendar.write", "host:calendar.delete"
    )
    only_write = _issue(api_client, "host:calendar.write")
    directory = _issue(api_client, "host:calendar.read", "host:tasks.read")
    contacts = _issue(
        api_client, "host:contacts.read", "host:contacts.write", "host:contacts.delete"
    )
    api_client.cookies.clear()

    other_path = f"{_EVENTS}/{other_resource['id']}"
    assert api_client.get(other_path, headers=all_event).status_code == 404
    assert (
        api_client.get(f"{_EVENTS}/uid:{other_resource['uid']}", headers=all_event).status_code
        == 404
    )
    assert (
        api_client.get(f"{other_path}/occurrences", params=_WINDOW, headers=all_event).status_code
        == 404
    )
    assert (
        api_client.patch(other_path, headers=all_event, json={"summary": "deny"}).status_code == 404
    )
    assert api_client.delete(other_path, headers=all_event).status_code == 404
    assert api_client.get(f"{_CALENDARS}/{other_calendar}", headers=directory).status_code == 404
    assert (
        api_client.get(f"{_ADDRESSBOOKS}/{other_addressbook}", headers=contacts).status_code == 404
    )
    assert (
        api_client.get(
            f"{_CONTACTS}/{other_contact.json()['id']}/photo", headers=contacts
        ).status_code
        == 404
    )

    own = api_client.post(_EVENTS, headers=all_event, json=_event_data(calendar))
    assert own.status_code == 201, own.text
    path = f"{_EVENTS}/{own.json()['id']}"
    assert (
        api_client.patch(path, headers=all_event, json={"calendar_id": other_calendar}).status_code
        == 404
    )
    assert (
        api_client.patch(path, headers=only_write, json={"calendar_id": destination}).status_code
        == 403
    )
    moved = api_client.patch(path, headers=all_event, json={"calendar_id": destination})
    assert moved.status_code == 200, moved.text
    assert moved.json()["collection_id"] == destination


def test_pat_contact_photo_has_separate_read_write_and_delete_scopes(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    login(api_client, api_account)
    addressbook = _collection(api_client, _ADDRESSBOOKS)
    read = _issue(api_client, "host:contacts.read")
    write = _issue(api_client, "host:contacts.write")
    delete = _issue(api_client, "host:contacts.delete")
    api_client.cookies.clear()

    created = api_client.post(
        _CONTACTS, headers=write, json={"addressbook_id": addressbook, "fn": "Contact"}
    )
    assert created.status_code == 201, created.text
    path = f"{_CONTACTS}/{created.json()['id']}/photo"
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc`\x00\x02"
        b"\x00\x00\x05\x00\x01\xa5\xf6E@\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    denied = api_client.put(path, headers={**read, "Content-Type": "image/png"}, content=png)
    assert denied.status_code == 403, denied.text
    saved = api_client.put(path, headers={**write, "Content-Type": "image/png"}, content=png)
    assert saved.status_code == 200, saved.text
    assert api_client.get(path, headers=read).content == png
    assert api_client.get(path, headers=write).status_code == 403
    assert api_client.delete(path, headers=write).status_code == 403
    assert api_client.delete(path, headers=delete).status_code == 204


def test_pat_time_scopes_cover_cross_domain_record_links(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    csrf = login(api_client, api_account)
    calendar = _collection(api_client, _CALENDARS)
    event = api_client.post(_EVENTS, headers=csrf, json=_event_data(calendar))
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]
    body = {
        "description": "Time spent",
        "started_at": "2026-09-07T09:00:00Z",
        "ended_at": "2026-09-07T10:00:00Z",
        "linked_resource_id": event_id,
    }
    record = api_client.post(_TIME, headers=csrf, json=body)
    assert record.status_code == 201, record.text
    path = f"{_TIME}/{record.json()['id']}"
    only_time = _issue(api_client, "host:time.read", "host:time.write")
    calendar_read = _issue(api_client, "host:time.read", "host:calendar.read", "host:tasks.read")
    pure_write = _issue(api_client, "host:time.write")
    with_event_read = _issue(api_client, "host:time.read", "host:time.write", "host:calendar.read")
    api_client.cookies.clear()

    denied = api_client.patch(path, headers=pure_write, json={"reminded_at": None})
    assert denied.status_code == 403, denied.text
    assert "Time spent" not in denied.text

    detail = api_client.get(path, headers=only_time)
    assert detail.status_code == 200, detail.text
    assert detail.json()["description"] == "Time spent"
    assert detail.json()["linked_resource_id"] is None
    assert (
        api_client.get(
            f"{_TIME}/calendar",
            headers=only_time,
            params={
                "start": body["started_at"],
                "end": body["ended_at"],
            },
        ).status_code
        == 403
    )
    projection = api_client.get(
        f"{_TIME}/calendar",
        headers=calendar_read,
        params={"start": body["started_at"], "end": body["ended_at"]},
    )
    assert projection.status_code == 200, projection.text
    assert projection.json()["items"][0]["linked_collection_id"] == calendar
    assert detail.json()["linked_summary"] is None
    assert detail.json()["planned_end_at"] is None
    summary = api_client.get(f"{_TIME}/summary", params=_WINDOW, headers=only_time)
    assert summary.status_code == 200, summary.text
    assert summary.json()["total_seconds"] == 3600
    assert summary.json()["by_link"] == []
    assert api_client.post(_TIME, headers=only_time, json=body).status_code == 403
    assert (
        api_client.get(
            _TIME, headers=only_time, params={"linked_resource_id": event_id}
        ).status_code
        == 403
    )
    assert (
        api_client.patch(path, headers=only_time, json={"linked_resource_id": None}).status_code
        == 403
    )
    updated = api_client.patch(path, headers=only_time, json={"description": "Updated hours"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["linked_summary"] is None

    visible = api_client.get(path, headers=with_event_read)
    assert visible.status_code == 200, visible.text
    assert visible.json()["linked_summary"] == "Private meeting"
    assert api_client.post(_TIME, headers=with_event_read, json=body).status_code == 201
    assert (
        api_client.get(
            _TIME, headers=with_event_read, params={"linked_resource_id": event_id}
        ).status_code
        == 200
    )


def _calendar(uid: str, summary: str, *, extra: str = "") -> str:
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{summary}\r\n"
        "DTSTART:20260907T090000Z\r\nDTEND:20260907T100000Z\r\nEND:VEVENT\r\n"
        f"{extra}END:VCALENDAR\r\n"
    )


@pytest.fixture
async def calendar_visibility_resources(
    integration_settings: Settings, api_account: tuple[str, str]
) -> tuple[list[int], int, int]:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    runtime = RuntimeSettings.defaults()
    task = "BEGIN:VTODO\r\nUID:private\r\nSUMMARY:Private task\r\nEND:VTODO\r\n"
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, api_account[0])
            collections = CollectionService()
            calendars = await collections.list_calendars(session, user.id)
            local = next(row for row in calendars if row.is_writable)
            highlights = next(row for row in calendars if not row.is_writable)
            resources = ResourceService(runtime)
            raw_payloads = (
                _calendar("mixed", "Event", extra=task),
                f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{task}END:VCALENDAR\r\n"
                + _calendar("multiple", "Event"),
            )
            hidden_ids: list[int] = []
            for raw in raw_payloads:
                result = await resources.put(
                    session,
                    collection_id=local.id,
                    href=f"legacy-{len(hidden_ids)}.ics",
                    raw_data=raw,
                )
                hidden_ids.append(result.resource_id)
            visible = await resources.put(
                session,
                collection_id=local.id,
                href="visible.ics",
                raw_data=_calendar("duplicate", "Visible event"),
            )
            derived = await resources.put(
                session,
                collection_id=highlights.id,
                href="derived.ics",
                raw_data=_calendar("duplicate", "Private birthday"),
                generated_kind="birthday",
                meta=WriteMeta(actor_type="system", source="job"),
            )
            return hidden_ids, visible.resource_id, derived.resource_id
    finally:
        await engine.dispose()


def test_pat_excludes_mixed_and_hidden_calendar_resources(
    api_client: TestClient,
    api_account: tuple[str, str],
    calendar_visibility_resources: tuple[list[int], int, int],
) -> None:
    legacy_ids, visible, derived = calendar_visibility_resources
    login(api_client, api_account)
    bearer = _issue(api_client, "host:calendar.read", "host:calendar.write", "host:calendar.delete")
    with_contacts = _issue(api_client, "host:calendar.read", "host:contacts.read")
    for resource_id in legacy_ids:
        session_view = api_client.get(f"{_EVENTS}/{resource_id}")
        assert session_view.status_code == 200, session_view.text
        assert "Private task" in session_view.json()["raw_data"]
    assert api_client.get(f"{_EVENTS}/uid:duplicate").status_code == 409
    api_client.cookies.clear()

    for resource_id in [*legacy_ids, derived]:
        path = f"{_EVENTS}/{resource_id}"
        assert api_client.get(path, headers=bearer).status_code == 404
        assert (
            api_client.get(f"{path}/occurrences", headers=bearer, params=_WINDOW).status_code == 404
        )
        assert api_client.patch(path, headers=bearer, json={"summary": "Denied"}).status_code == 404
        assert api_client.delete(path, headers=bearer).status_code == 404
    by_uid = api_client.get(f"{_EVENTS}/uid:duplicate", headers=bearer)
    assert by_uid.status_code == 200, by_uid.text
    assert by_uid.json()["id"] == visible
    assert api_client.get(f"{_EVENTS}/uid:duplicate", headers=with_contacts).status_code == 409
    listed = api_client.get(_EVENTS, headers=bearer, params=_WINDOW)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [visible]


@pytest.fixture
async def mixed_contact_resources(
    integration_settings: Settings, api_account: tuple[str, str]
) -> tuple[int, int]:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    runtime = RuntimeSettings.defaults()
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, api_account[0])
            collections = CollectionService()
            original = (await collections.list_addressbooks(session, user.id))[0]
            other = await collections.create_with_slug(
                session,
                user_id=user.id,
                collection_type="addressbook",
                slug="other-contacts",
                name="Other contacts",
                supported_components=["VCARD"],
                runtime=runtime,
            )
            resources = ResourceService(runtime)
            card = "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:shared-card\r\nFN:Person\r\nEND:VCARD\r\n"
            normal = await resources.put(
                session, collection_id=original.id, href="normal.vcf", raw_data=card
            )
            mixed = await resources.put(
                session,
                collection_id=other.id,
                href="mixed.vcf",
                raw_data=card
                + (
                    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\n"
                    "UID:private\r\nSUMMARY:Private task\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"
                ),
            )
            return mixed.resource_id, normal.resource_id
    finally:
        await engine.dispose()


def test_pat_excludes_mixed_contact_payloads(
    api_client: TestClient, api_account: tuple[str, str], mixed_contact_resources: tuple[int, int]
) -> None:
    mixed, normal = mixed_contact_resources
    login(api_client, api_account)
    bearer = _issue(api_client, "host:contacts.read", "host:contacts.write", "host:contacts.delete")
    hidden_path = f"{_CONTACTS}/{mixed}"
    uid_path = f"{_CONTACTS}/uid:shared-card"
    assert "Private task" in api_client.get(hidden_path).json()["raw_data"]
    assert api_client.get(uid_path).status_code == 409
    api_client.cookies.clear()

    visible = api_client.get(uid_path, headers=bearer)
    assert visible.status_code == 200, visible.text
    assert visible.json()["id"] == normal
    listed = api_client.get(_CONTACTS, params={"q": "Person"}, headers=bearer)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [normal]
    assert api_client.get(hidden_path, headers=bearer).status_code == 404
    assert api_client.patch(hidden_path, headers=bearer, json={"fn": "Denied"}).status_code == 404
    assert api_client.delete(hidden_path, headers=bearer).status_code == 404
    assert api_client.delete(f"{hidden_path}/photo", headers=bearer).status_code == 404


async def test_pat_edit_returns_conflict_while_resource_is_being_changed(
    api_client: TestClient, api_account: tuple[str, str], integration_settings: Settings
) -> None:
    csrf = login(api_client, api_account)
    bearer = _issue(
        api_client,
        "host:calendar.read",
        "host:calendar.write",
        "host:calendar.delete",
        "host:time.write",
    )
    calendar = _collection(api_client, _CALENDARS)
    created = api_client.post(_EVENTS, headers=csrf, json=_event_data(calendar))
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    path = f"{_EVENTS}/{resource_id}"
    api_client.cookies.clear()

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            locked = await session.scalar(
                select(DavResource.id).where(DavResource.id == resource_id).with_for_update()
            )
            assert locked == resource_id
            blocked = api_client.patch(path, headers=bearer, json={"summary": "Retry this"})
            assert blocked.status_code == 409, blocked.text
            assert api_client.delete(path, headers=bearer).status_code == 409
            blocked_link = api_client.post(
                _TIME, headers=bearer, json={"linked_resource_id": resource_id}
            )
            assert blocked_link.status_code == 409, blocked_link.text
    finally:
        await engine.dispose()
    response = api_client.patch(path, headers=bearer, json={"summary": "Retried"})
    assert response.status_code == 200, response.text


async def test_pat_rejects_uid_replacement_committed_before_lock(
    integration_settings: Settings, api_account: tuple[str, str]
) -> None:
    """请求选中旧 UID 后，同 href 被另一连接换成不同 UID，不能继续写入。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as setup:
            user = await UserService().get_by_username(setup, api_account[0])
            calendars = await CollectionService().list_calendars(setup, user.id)
            calendar = next(row.id for row in calendars if row.is_writable)
            original = await ResourceService(RuntimeSettings.defaults()).put(
                setup, collection_id=calendar, href="replace.ics", raw_data=_calendar("old", "A")
            )
        async with session_scope(factory) as reader:
            selected = await reader.get(DavResource, original.resource_id)
            assert selected is not None and selected.uid == "old"
            async with session_scope(factory) as writer:
                replacement = await ResourceService(RuntimeSettings.defaults()).put(
                    writer,
                    collection_id=calendar,
                    href="replace.ics",
                    raw_data=_calendar("new", "B"),
                )
                assert replacement.resource_id == original.resource_id
            with pytest.raises(NotFoundError):
                await lock_owned_resource(reader, user.id, selected)
    finally:
        await engine.dispose()


def test_task_project_requires_web_session(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    """现有待办令牌不获得原生项目与层级权限。"""
    login(api_client, api_account)
    calendar = _collection(api_client, _CALENDARS)
    token = _issue(api_client, "host:tasks.read", "host:tasks.write")
    api_client.cookies.clear()
    assert api_client.get(f"{_TASKS}/organization", headers=token).status_code == 401
    assert api_client.get(_TASKS, headers=token, params={"project_id": 1}).status_code == 403
    assert (
        api_client.post(
            _TASKS,
            headers=token,
            json={"calendar_id": calendar, "summary": "test", "organization": {"parent_id": 1}},
        ).status_code
        == 403
    )


def test_project_fields_require_web_session(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    """日历、待办和工时权限不能读写用户项目。"""
    c = api_client
    csrf = login(c, api_account)
    calendar = _collection(c, _CALENDARS)
    pat = _issue(
        c,
        "host:calendar.read",
        "host:calendar.write",
        "host:tasks.read",
        "host:time.read",
        "host:time.write",
    )
    pid = c.post(_TASKS + "/projects", headers=csrf, json={"name": "internal"}).json()["id"]
    data = {**_event_data(calendar), "project_id": pid}
    event = c.post(_EVENTS, headers=csrf, json=data).json()["id"]
    record = c.post(_TIME, headers=csrf, json={"project_id": pid}).json()
    c.cookies.clear()
    assert c.get(_TASKS + "/projects", headers=pat).status_code in {401, 403}
    for url in [_TIME, _EVENTS, _TASKS]:
        assert c.get(url, headers=pat, params={**_WINDOW, "project_id": pid}).status_code == 403
    assert c.post(_EVENTS, headers=pat, json=data).status_code == 403
    assert c.post(_TIME, headers=pat, json={"project_id": pid}).status_code == 403
    for url, version in [
        (f"{_EVENTS}/{event}", "project_revision"),
        (f"{_TIME}/{record['id']}", "project_version"),
    ]:
        detail = c.get(url, headers=pat).json()
        assert detail["project_id"] is None and detail[version] is None
        assert c.patch(url, headers=pat, json={"project_id": None}).status_code == 403
