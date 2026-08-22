"""REST 标签、历史、回收站。"""

from __future__ import annotations

import asyncio
import uuid
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from meridian.core.clock import get_clock
from meridian.core.config import Settings
from meridian.core.job_registry import JOBS
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.service import JobService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.jobs.context import JobContext
from meridian.jobs.tasks.tags import run as run_tags_rewrite
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login
from tests.integration.test_write_pipeline import SAMPLE

pytestmark = pytest.mark.integration

RENAMED = SAMPLE.replace(b"CATEGORIES:STUDY,AMC10", b"CATEGORIES:study-group")
EVENT_UID = "pipeline-event@meridian.test"
EVENT_REF = quote(f"uid:{EVENT_UID}", safe="")


async def _run_tag_operation(settings: Settings, queue_id: int) -> None:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            item = await JobService().get_queue_item(session, queue_id)
            item.priority = 99_999
            item.run_after = get_clock().now()
            claimed = await JobService().claim(session, worker_id="tags-api-test")
            assert claimed is not None
            claimed_item, run = claimed
            assert claimed_item.id == queue_id
            ctx = JobContext(
                factory=factory,
                run_id=run.id,
                queue_id=claimed_item.id,
                worker_id="tags-api-test",
                job_name=claimed_item.job_name,
                payload=dict(claimed_item.payload),
                descriptor=JOBS.get(claimed_item.job_name),
            )
            run_id = run.id
        await run_tags_rewrite(ctx)
        async with session_scope(factory) as session:
            item = await JobService().get_queue_item(session, queue_id)
            run = await JobService().get_run(session, run_id)
            await JobService().complete(session, item, run)
    finally:
        await engine.dispose()


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(next(item["id"] for item in calendars if item["slug"] == "calendar"))


def _import_ics(
    client: TestClient, headers: dict[str, str], payload: bytes, *, on_conflict: str
) -> dict[str, object]:
    calendar_id = _calendar_id(client)
    response = client.post(
        "/api/v1/import",
        data={"collection_id": str(calendar_id), "on_conflict": on_conflict},
        files={"file": ("sample.ics", payload, "text/calendar")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def test_tags_rename_delete_and_history(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    imported = _import_ics(api_client, headers, SAMPLE, on_conflict="skip")
    assert imported["created"] == 1

    tags = api_client.get("/api/v1/tags")
    assert tags.status_code == 200
    names = {item["name"] for item in tags.json()["items"]}
    assert "study" in names
    assert "amc10" in names

    renamed = api_client.patch("/api/v1/tags/amc10", json={"name": "contest"}, headers=headers)
    assert renamed.status_code == 202, renamed.text
    rename_body = renamed.json()
    assert rename_body["state"] == "pending"
    assert rename_body["processed"] == 0
    assert rename_body["total"] == 0
    assert rename_body["error"] is None
    assert renamed.headers.get("location") == f"/api/v1/tags/operations/{rename_body['id']}"
    pending = api_client.get(f"/api/v1/tags/operations/{rename_body['id']}")
    assert pending.status_code == 200
    assert pending.json()["state"] == "pending"
    asyncio.run(_run_tag_operation(integration_settings, int(rename_body["id"])))
    done = api_client.get(f"/api/v1/tags/operations/{rename_body['id']}")
    assert done.status_code == 200
    assert done.json()["state"] == "done"
    assert done.json()["error"] is None

    deleted = api_client.delete("/api/v1/tags/study", headers=headers)
    assert deleted.status_code == 202, deleted.text
    delete_body = deleted.json()
    assert delete_body["state"] == "pending"
    asyncio.run(_run_tag_operation(integration_settings, int(delete_body["id"])))
    leftover = {item["name"] for item in api_client.get("/api/v1/tags").json()["items"]}
    assert "study" not in leftover
    assert "contest" in leftover

    history = api_client.get(f"/api/v1/history/event/{EVENT_REF}")
    assert history.status_code == 200, history.text
    versions = history.json()["items"]
    assert versions
    assert any(row["source"] == "import" for row in versions)

    overwritten = _import_ics(api_client, headers, RENAMED, on_conflict="overwrite")
    assert overwritten["overwritten"] == 1
    listed = api_client.get(f"/api/v1/history/event/{EVENT_REF}")
    assert listed.status_code == 200
    items = listed.json()["items"]
    latest = items[-1]
    detail = api_client.get(f"/api/v1/history/event/{EVENT_REF}/{latest['version']}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["parsed"]["summary"] == "AMC 数论练习"
    assert any(hunk["path"] == "CATEGORIES" for hunk in body["diff"])

    first = items[0]["version"]
    restored = api_client.post(
        f"/api/v1/history/event/{EVENT_REF}/{first}/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["uid"] == EVENT_UID


def test_tag_color_patch_sets_clears_and_rejects(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    _import_ics(api_client, headers, SAMPLE, on_conflict="skip")

    colored = api_client.patch("/api/v1/tags/study", json={"color": "#AaBb12"}, headers=headers)
    assert colored.status_code == 200, colored.text
    assert colored.json()["name"] == "study"
    assert colored.json()["color"] == "#AaBb12"
    assert "counts" in colored.json()

    cleared_empty = api_client.patch("/api/v1/tags/study", json={"color": ""}, headers=headers)
    assert cleared_empty.status_code == 200, cleared_empty.text
    assert cleared_empty.json()["color"] is None

    api_client.patch("/api/v1/tags/study", json={"color": "#112233"}, headers=headers)
    cleared_null = api_client.patch("/api/v1/tags/study", json={"color": None}, headers=headers)
    assert cleared_null.status_code == 200, cleared_null.text
    assert cleared_null.json()["color"] is None

    invalid = api_client.patch("/api/v1/tags/study", json={"color": "red"}, headers=headers)
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_payload"


def test_tag_operation_is_user_scoped(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    _import_ics(api_client, headers, SAMPLE, on_conflict="skip")
    renamed = api_client.patch("/api/v1/tags/amc10", json={"name": "contest"}, headers=headers)
    assert renamed.status_code == 202, renamed.text
    op_id = renamed.json()["id"]

    other_name = f"other-{uuid.uuid4().hex[:12]}"
    other_password = "login-pw"

    async def _create_other() -> None:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                await UserService().create_user(
                    session,
                    username=other_name,
                    password=other_password,
                    tzid=TEST_USER_TZID,
                    runtime=RuntimeSettings.defaults(),
                )
        finally:
            await engine.dispose()

    asyncio.run(_create_other())
    other_headers = login(api_client, (other_name, other_password))
    hidden = api_client.get(f"/api/v1/tags/operations/{op_id}", headers=other_headers)
    assert hidden.status_code == 404


def test_trash_list_and_restore_http(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, api_account)
    _import_ics(api_client, headers, SAMPLE, on_conflict="skip")
    me = api_client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    user_id = me.json()["user"]["id"]

    async def _soft_delete() -> None:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                resources = ResourceService(RuntimeSettings.defaults())
                resource = await resources.get_owned_by_uid(session, user_id, EVENT_UID)
                await resources.delete(
                    session,
                    resource_id=resource.id,
                    meta=WriteMeta(actor_id=user_id, source="rest"),
                )
        finally:
            await engine.dispose()

    asyncio.run(_soft_delete())

    listed = api_client.get("/api/v1/trash", params={"type": "event"})
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(item["uid"] == EVENT_UID for item in items)
    resource_id = next(item["id"] for item in items if item["uid"] == EVENT_UID)

    restored = api_client.post(
        f"/api/v1/trash/event/{resource_id}/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["uid"] == EVENT_UID

    after = api_client.get("/api/v1/trash", params={"type": "event"})
    assert after.status_code == 200
    assert EVENT_UID not in {item["uid"] for item in after.json()["items"]}
