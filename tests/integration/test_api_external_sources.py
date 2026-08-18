"""REST 外部 CalDAV 源：CRUD、连接测试、手动同步入队。"""

from __future__ import annotations

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

import meridian.jobs.tasks  # noqa: F401
from meridian.core.errors import UnknownJobError
from meridian.core.job_registry import JOBS
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_PASSWORD = "caldav-rest-secret-pw"
_USERNAME = "dav-user"
_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)


def _assert_no_secrets(payload: object, secret: str) -> None:
    if isinstance(payload, dict):
        assert "password" not in payload
        assert "encrypted_credentials" not in payload
        for value in payload.values():
            _assert_no_secrets(value, secret)
        return
    if isinstance(payload, list):
        for item in payload:
            _assert_no_secrets(item, secret)
        return
    if isinstance(payload, str):
        assert secret not in payload


def _create_source(
    client: TestClient, headers: dict[str, str], *, name: str = "School"
) -> dict[str, object]:
    created = client.post(
        "/api/v1/external-sources",
        json={
            "name": name,
            "base_url": "https://cal.example.test/dav/",
            "username": _USERNAME,
            "password": _PASSWORD,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert isinstance(body, dict)
    _assert_no_secrets(body, _PASSWORD)
    assert _PASSWORD not in created.text
    return body


def test_external_sources_require_auth(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/external-sources").status_code == 401


def test_crud_hides_password(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    created = _create_source(api_client, headers)
    assert created["username"] == _USERNAME
    assert created["name"] == "School"
    assert created["kind"] == "caldav"
    source_id = created["id"]

    listed = api_client.get("/api/v1/external-sources")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(item["id"] == source_id for item in items)
    _assert_no_secrets(listed.json(), _PASSWORD)
    match = next(item for item in items if item["id"] == source_id)
    assert match["username"] == _USERNAME

    fetched = api_client.get(f"/api/v1/external-sources/{source_id}")
    assert fetched.status_code == 200, fetched.text
    _assert_no_secrets(fetched.json(), _PASSWORD)
    assert fetched.json()["username"] == _USERNAME

    rotated = "caldav-rest-rotated-pw"
    patched = api_client.patch(
        f"/api/v1/external-sources/{source_id}",
        json={"password": rotated, "name": "Work"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    _assert_no_secrets(body, _PASSWORD)
    _assert_no_secrets(body, rotated)
    assert rotated not in patched.text
    assert body["name"] == "Work"
    assert body["username"] == _USERNAME

    deleted = api_client.delete(f"/api/v1/external-sources/{source_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/external-sources/{source_id}")
    assert missing.status_code == 404


def _calendar_207(href: str, display_name: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f"<D:multistatus {_NS}>"
        "<D:response>"
        f"<D:href>{href}</D:href>"
        "<D:propstat><D:prop>"
        f"<D:displayname>{display_name}</D:displayname>"
        "<D:resourcetype><D:collection/><C:calendar/></D:resourcetype>"
        "<D:sync-token>http://cal.example.test/ns/sync/work</D:sync-token>"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
        "</D:response></D:multistatus>"
    ).encode()


@respx.mock
def test_connection_success(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    base = "https://caldav-ok.example.test"
    calendar_path = "/dav/calendars/alice/work/"
    start = f"{base}{calendar_path}"
    respx.route(method="PROPFIND", url=f"{base}/.well-known/caldav").mock(
        return_value=httpx.Response(404)
    )
    respx.route(method="PROPFIND", url=start).mock(
        return_value=httpx.Response(207, content=_calendar_207(calendar_path, "Work"))
    )
    response = api_client.post(
        "/api/v1/external-sources/test-connection",
        json={"base_url": start, "username": _USERNAME, "password": _PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    _assert_no_secrets(body, _PASSWORD)
    assert body["ok"] is True
    assert body["error"] is None
    assert body["calendars"]
    first = body["calendars"][0]
    assert first["href"] == start
    assert first["display_name"] == "Work"
    assert first["supports_sync_collection"] is True


@respx.mock
def test_connection_unauthorized(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    start = "https://caldav-401.example.test/dav/"
    respx.route(method="PROPFIND").mock(return_value=httpx.Response(401))
    response = api_client.post(
        "/api/v1/external-sources/test-connection",
        json={"base_url": start, "username": _USERNAME, "password": _PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    _assert_no_secrets(body, _PASSWORD)
    assert body["ok"] is False
    assert body["error"]
    assert body["calendars"] == []


def test_enqueue_sync(api_client: TestClient, api_account: tuple[str, str]) -> None:
    try:
        JOBS.get("external_sync")
    except UnknownJobError:
        pytest.skip("external_sync job not registered")
    headers = login(api_client, api_account)
    created = _create_source(api_client, headers, name="Sync me")
    source_id = created["id"]
    enqueued = api_client.post(
        f"/api/v1/external-sources/{source_id}/sync",
        headers=headers,
    )
    assert enqueued.status_code == 200, enqueued.text
    body = enqueued.json()
    _assert_no_secrets(body, _PASSWORD)
    assert body["queue_id"]
    assert body["job_name"] == "external_sync"
    assert body["state"] == "pending"

    missing = api_client.post("/api/v1/external-sources/999999999/sync", headers=headers)
    assert missing.status_code == 404
