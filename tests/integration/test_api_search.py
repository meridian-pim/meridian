"""REST GET /api/v1/search。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login
from tests.integration.test_write_pipeline import SAMPLE_VCARD

pytestmark = pytest.mark.integration

EXAM_ICS = f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:exam-search@meridian.test
DTSTART;TZID={TEST_USER_TZID}:20260820T090000
DTEND;TZID={TEST_USER_TZID}:20260820T110000
SUMMARY:考试
CATEGORIES:exam
END:VEVENT
END:VCALENDAR
""".encode()

PHONE_VCARD = SAMPLE_VCARD.replace(b"+15550100", b"+155512345678").replace(
    b"pipeline-contact@meridian.test", b"search-phone@meridian.test"
)


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(next(item["id"] for item in calendars if item["slug"] == "calendar"))


def _addressbook_id(client: TestClient) -> int:
    books = client.get("/api/v1/addressbooks").json()["items"]
    return int(next(item["id"] for item in books if item["slug"] == "contacts"))


def _import(
    client: TestClient,
    headers: dict[str, str],
    *,
    collection_id: int,
    filename: str,
    payload: bytes,
    content_type: str,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/import",
        data={"collection_id": str(collection_id), "on_conflict": "skip"},
        files={"file": (filename, payload, content_type)},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    assert body["failed"] == 0, body
    assert body["created"] >= 1, body
    return body


def _hit_keys(hit: dict[str, object]) -> None:
    assert set(hit) >= {
        "kind",
        "id",
        "collection_id",
        "uid",
        "summary",
        "snippet",
        "score",
        "instance_start",
        "extra",
    }


async def _create_account(settings: Settings) -> tuple[str, str]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    username = f"api-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
        return username, password
    finally:
        await engine.dispose()


@pytest.fixture
async def other_api_account(
    integration_settings: Settings, migrated_database: None
) -> tuple[str, str]:
    del migrated_database
    return await _create_account(integration_settings)


def test_search_requires_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/search", params={"q": "考试"}).status_code == 401


def test_search_keyword_and_tag(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    _import(
        api_client,
        headers,
        collection_id=_calendar_id(api_client),
        filename="exam.ics",
        payload=EXAM_ICS,
        content_type="text/calendar",
    )
    found = api_client.get(
        "/api/v1/search",
        params=[("q", "考试"), ("tags_any", "exam")],
    )
    assert found.status_code == 200, found.text
    body = found.json()
    assert "next_cursor" in body
    events = body["events"]
    assert events
    assert any(hit["summary"] == "考试" for hit in events)
    hit = next(item for item in events if item["summary"] == "考试")
    _hit_keys(hit)
    assert hit["kind"] == "event"
    assert hit["id"] in {item["id"] for item in body["items"]}
    contacts_only = api_client.get(
        "/api/v1/search",
        params=[("q", "考试"), ("kinds", "contact")],
    )
    assert contacts_only.status_code == 200
    assert contacts_only.json()["events"] == []
    assert contacts_only.json()["items"] == []


def test_search_hides_other_users(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    headers = login(api_client, api_account)
    _import(
        api_client,
        headers,
        collection_id=_calendar_id(api_client),
        filename="exam.ics",
        payload=EXAM_ICS,
        content_type="text/calendar",
    )
    own = api_client.get("/api/v1/search", params={"q": "考试"})
    assert own.status_code == 200
    assert own.json()["events"]

    login(api_client, other_api_account)
    hidden = api_client.get("/api/v1/search", params={"q": "考试"})
    assert hidden.status_code == 200, hidden.text
    body = hidden.json()
    assert body["events"] == []
    assert body["tasks"] == []
    assert body["contacts"] == []
    assert body["time_records"] == []
    assert body["items"] == []


def test_search_phone_suffix(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    _import(
        api_client,
        headers,
        collection_id=_addressbook_id(api_client),
        filename="ada.vcf",
        payload=PHONE_VCARD,
        content_type="text/vcard",
    )
    found = api_client.get(
        "/api/v1/search",
        params=[("q", "12345678"), ("kinds", "contact")],
    )
    assert found.status_code == 200, found.text
    contacts = found.json()["contacts"]
    assert contacts
    assert any(hit["summary"] == "Ada Lovelace" for hit in contacts)
    hit = contacts[0]
    _hit_keys(hit)
    assert hit["kind"] == "contact"


def test_search_syntax_hash_tag(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    _import(
        api_client,
        headers,
        collection_id=_calendar_id(api_client),
        filename="exam.ics",
        payload=EXAM_ICS,
        content_type="text/calendar",
    )
    found = api_client.get("/api/v1/search", params={"q": "#exam"})
    assert found.status_code == 200, found.text
    events = found.json()["events"]
    assert any(hit["summary"] == "考试" for hit in events)


def test_search_time_records(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/time-records",
        headers=headers,
        json={
            "description": "review pull requests",
            "started_at": "2026-09-07T09:00:00+08:00",
            "ended_at": "2026-09-07T10:00:00+08:00",
        },
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]

    found = api_client.get(
        "/api/v1/search",
        params=[("q", "pull requests"), ("kinds", "time_record")],
    )
    assert found.status_code == 200, found.text
    body = found.json()
    assert "time_records" in body
    records = body["time_records"]
    assert records
    hit = next(item for item in records if item["id"] == record_id)
    _hit_keys(hit)
    assert hit["kind"] == "time_record"
    assert hit["summary"] == "review pull requests"
    assert hit["snippet"] == "review pull requests"
    assert hit["instance_start"] == "2026-09-07T01:00:00+00:00"
    assert hit["id"] in {item["id"] for item in body["items"]}
