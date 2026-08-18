"""REST 导入导出。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login
from tests.integration.test_write_pipeline import SAMPLE

pytestmark = pytest.mark.integration


def test_import_ics_and_export(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    calendars = api_client.get("/api/v1/calendars").json()["items"]
    calendar_id = next(item["id"] for item in calendars if item["slug"] == "calendar")
    imported = api_client.post(
        "/api/v1/import",
        data={"collection_id": str(calendar_id), "on_conflict": "skip"},
        files={"file": ("sample.ics", SAMPLE, "text/calendar")},
        headers=headers,
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["created"] == 1
    assert body["failed"] == 0
    again = api_client.post(
        "/api/v1/import",
        data={"collection_id": str(calendar_id), "on_conflict": "skip"},
        files={"file": ("sample.ics", SAMPLE, "text/calendar")},
        headers=headers,
    )
    assert again.json()["skipped"] == 1
    exported = api_client.get(f"/api/v1/export/calendars/{calendar_id}")
    assert exported.status_code == 200
    assert b"BEGIN:VEVENT" in exported.content
    assert b"AMC" in exported.content
