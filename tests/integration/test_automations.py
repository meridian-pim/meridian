"""自动化 REST、webhook 与资源触发的 PostgreSQL 集成验证。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_SCRIPT = "async def run(event, api):\n    api.log('received')\n"


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(next(item["id"] for item in calendars if item["slug"] == "calendar"))


def test_automation_crud_and_webhook_authentication(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "incoming hook",
            "trigger_type": "webhook",
            "trigger_config": {},
            "match": {},
            "script": _SCRIPT,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    rule_id = body["id"]
    secret = body["webhook_secret"]
    assert secret
    assert api_client.get(f"/api/v1/automations/{rule_id}", headers=headers).status_code == 200
    assert any(
        item["id"] == rule_id
        for item in api_client.get("/api/v1/automations", headers=headers).json()
    )
    updated = api_client.put(
        f"/api/v1/automations/{rule_id}",
        headers=headers,
        json={
            "name": "renamed hook",
            "trigger_type": "webhook",
            "trigger_config": {},
            "match": {},
            "script": _SCRIPT,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "renamed hook"
    other_headers = login(api_client, other_api_account)
    assert (
        api_client.get(f"/api/v1/automations/{rule_id}", headers=other_headers).status_code == 404
    )
    # login() mutates the shared client's session cookie as well as returning CSRF headers.
    headers = login(api_client, api_account)
    assert (
        api_client.post(
            f"/api/v1/automations/webhooks/{rule_id}",
            json={"source": "test"},
            headers={"Authorization": "Bearer wrong"},
        ).status_code
        == 401
    )
    response = api_client.post(
        f"/api/v1/automations/webhooks/{rule_id}",
        json={"source": "test"},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 202, response.text
    assert (
        api_client.get(
            "/api/v1/automations/runs", params={"rule_id": rule_id}, headers=headers
        ).status_code
        == 200
    )
    assert api_client.delete(f"/api/v1/automations/{rule_id}", headers=headers).status_code == 204


def test_task_write_enqueues_matching_automation_in_same_transaction(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created_rule = api_client.post(
        "/api/v1/automations",
        headers=headers,
        json={
            "name": "new task hook",
            "trigger_type": "on_change",
            "trigger_config": {"components": ["VTODO"]},
            "match": {"change_type": "create"},
            "script": _SCRIPT,
        },
    )
    assert created_rule.status_code == 201, created_rule.text
    rule_id = created_rule.json()["id"]
    calendar_id = _calendar_id(api_client)
    created_task = api_client.post(
        "/api/v1/tasks",
        headers=headers,
        json={"calendar_id": calendar_id, "summary": "Automation trigger"},
    )
    assert created_task.status_code == 201, created_task.text
    runs = api_client.get("/api/v1/automations/runs", params={"rule_id": rule_id}, headers=headers)
    assert runs.status_code == 200, runs.text
    assert runs.json()
