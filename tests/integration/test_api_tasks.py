"""REST 待办：创建、完成、completed 视图。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def test_tasks_require_auth(api_client: TestClient) -> None:
    listed = api_client.get("/api/v1/tasks")
    assert listed.status_code == 401


def test_create_complete_and_list_completed(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendar_id = _calendar_id(api_client)
    due = datetime.now(tz=ZoneInfo("Asia/Shanghai")).date().isoformat()
    created = api_client.post(
        "/api/v1/tasks",
        json={
            "calendar_id": calendar_id,
            "summary": "Write homework",
            "due": due,
            "time_type": "date",
            "status": "NEEDS-ACTION",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    resource_id = body["id"]
    uid = body["uid"]
    assert uid
    assert body["collection_id"] == calendar_id

    detail = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["summary"] == "Write homework"

    by_uid = api_client.get(f"/api/v1/tasks/uid:{uid}")
    assert by_uid.status_code == 200, by_uid.text
    assert by_uid.json()["id"] == resource_id

    done = api_client.post(f"/api/v1/tasks/{resource_id}/complete", headers=headers)
    assert done.status_code == 200, done.text
    completed = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert completed.status_code == 200
    parsed = completed.json()
    assert parsed["status"] == "COMPLETED"
    assert parsed["percent_complete"] == 100
    assert parsed["completed"]

    listed = api_client.get("/api/v1/tasks", params={"view": "completed"})
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(item["id"] == resource_id for item in items)

    deleted = api_client.delete(f"/api/v1/tasks/{resource_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/tasks/{resource_id}")
    assert missing.status_code == 404
