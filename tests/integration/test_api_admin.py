"""管理接口的管理员门闸、配置注册表、任务与系统统计。"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.core.settings_registry import REGISTRY
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_SECRET_FRAGMENTS = ("password", "secret", "token", "credential", "api_key", "private_key")


@pytest.fixture
async def admin_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"admin-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
                is_admin=True,
            )
        return username, password
    finally:
        await engine.dispose()


def _restore_setting(client: TestClient, headers: dict[str, str], key: str) -> None:
    response = client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": key, "unset": True}]},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _cancel_queue(client: TestClient, headers: dict[str, str], queue_id: int) -> None:
    response = client.post(f"/api/v1/admin/jobs/{queue_id}/cancel", headers=headers)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/admin/system", None),
        ("GET", "/api/v1/admin/settings", None),
        ("PATCH", "/api/v1/admin/settings", {"items": [{"key": "dav.debug_log", "value": False}]}),
        ("GET", "/api/v1/admin/jobs", None),
        ("GET", "/api/v1/admin/jobs/runs/1", None),
        ("GET", "/api/v1/admin/jobs/queue/1", None),
        ("GET", "/api/v1/admin/dav-requests", None),
        ("GET", "/api/v1/admin/dav-clients", None),
        ("GET", "/api/v1/admin/rate-limit-locks", None),
        ("POST", "/api/v1/admin/jobs", {"name": "system.reindex"}),
        ("POST", "/api/v1/admin/jobs/1/cancel", None),
        ("POST", "/api/v1/admin/jobs/1/retry", None),
        ("POST", "/api/v1/admin/restart", {"confirm": "restart"}),
    ],
)
def test_admin_routes_non_admin_is_403(
    api_client: TestClient,
    api_account: tuple[str, str],
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    headers = login(api_client, api_account)
    response = api_client.request(method, path, json=body, headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "permission_denied"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/admin/settings", None),
        ("PATCH", "/api/v1/admin/settings", {"items": [{"key": "dav.debug_log", "value": False}]}),
        ("GET", "/api/v1/admin/jobs", None),
        ("GET", "/api/v1/admin/jobs/runs/1", None),
        ("GET", "/api/v1/admin/jobs/queue/1", None),
        ("GET", "/api/v1/admin/dav-requests", None),
        ("GET", "/api/v1/admin/dav-clients", None),
        ("GET", "/api/v1/admin/rate-limit-locks", None),
        ("POST", "/api/v1/admin/jobs", {"name": "system.reindex"}),
        ("POST", "/api/v1/admin/restart", {"confirm": "restart"}),
    ],
)
def test_admin_new_routes_anonymous_is_401(
    api_client: TestClient,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    response = api_client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_admin_system_anonymous_is_401(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/admin/system")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_admin_system_non_admin_is_403(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    login(api_client, api_account)
    response = api_client.get("/api/v1/admin/system")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


def test_admin_system_ok_for_admin(api_client: TestClient, admin_account: tuple[str, str]) -> None:
    login(api_client, admin_account)
    response = api_client.get("/api/v1/admin/system")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "meridian"
    assert "version" in body
    assert "pending_restart" in body
    database = body["database"]
    assert isinstance(database["server_version"], str) and database["server_version"]
    assert database["pool_size"] >= 1
    assert database["checked_out"] >= 0
    assert database["size_bytes"] > 0
    migrations = body["migrations"]
    assert migrations["current"]
    assert migrations["head"]
    assert migrations["behind"] is False
    counts = body["counts"]
    for key in (
        "resources",
        "tombstones",
        "resource_versions",
        "collections",
        "vevent",
        "vtodo",
        "vcard",
        "vjournal",
    ):
        assert counts[key] >= 0
    assert body["build"]["git_commit"] is None or isinstance(body["build"]["git_commit"], str)
    assert body["build"]["build_time"] is None
    assert isinstance(body["build"]["commit_offset"], int)
    assert body["build"]["commit_offset"] >= 0
    assert "restart_strategy" in body


async def test_admin_denied_writes_audit(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    login(api_client, api_account)
    assert api_client.get("/api/v1/admin/system").status_code == 403
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            rows = list(
                (
                    await session.scalars(select(AuditLog).where(AuditLog.action == "admin.denied"))
                ).all()
            )
        assert rows
        assert any(row.detail.get("path") == "/api/v1/admin/system" for row in rows)
    finally:
        await engine.dispose()


def test_admin_settings_lists_defaults_and_overridden_flag(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    response = api_client.get("/api/v1/admin/settings")
    assert response.status_code == 200, response.text
    body = response.json()
    items = {item["key"]: item for item in body["items"]}
    assert set(items) == set(REGISTRY.keys())
    debug = items["dav.debug_log"]
    assert debug["group"] == "dav"
    assert debug["type"] == "bool"
    assert debug["default"] is False
    assert debug["restart_required"] is False
    assert debug["on_change"] == "none"
    pool = items["db.pool_size"]
    assert pool["restart_required"] is True
    assert "overridden" in pool
    logging_level = items["logging.level"]
    assert logging_level["allowed_values"] == ["DEBUG", "INFO", "WARNING", "ERROR"]
    assert any(
        not item["overridden"] and item["value"] == item["default"] for item in items.values()
    )
    _restore_setting(api_client, headers, "dav.debug_log")


def test_admin_settings_write_round_trip_and_pending_restart(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    written = api_client.patch(
        "/api/v1/admin/settings",
        json={
            "items": [
                {"key": "dav.debug_log", "value": True},
                {"key": "db.pool_size", "value": 7},
            ],
            "apply": False,
        },
        headers=headers,
    )
    try:
        assert written.status_code == 200, written.text
        body = written.json()
        items = {item["key"]: item for item in body["items"]}
        assert items["dav.debug_log"]["value"] is True
        assert items["dav.debug_log"]["overridden"] is True
        assert items["db.pool_size"]["value"] == 7
        assert items["db.pool_size"]["overridden"] is True
        assert "db.pool_size" in body["pending_restart"]
        listed = api_client.get("/api/v1/admin/settings")
        assert listed.status_code == 200
        listed_items = {item["key"]: item for item in listed.json()["items"]}
        assert listed_items["dav.debug_log"]["value"] is True
        assert "db.pool_size" in listed.json()["pending_restart"]
    finally:
        _restore_setting(api_client, headers, "dav.debug_log")
        _restore_setting(api_client, headers, "db.pool_size")


def test_admin_settings_unknown_and_invalid(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    unknown = api_client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": "not.a_real_key", "value": 1}]},
        headers=headers,
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "unknown_setting"
    invalid = api_client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": "db.pool_size", "value": 0}]},
        headers=headers,
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_setting"


def test_admin_settings_does_not_expose_secrets(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    login(api_client, admin_account)
    response = api_client.get("/api/v1/admin/settings")
    assert response.status_code == 200, response.text
    body = response.json()
    blob = str(body)
    assert "0" * 64 not in blob
    for item in body["items"]:
        key = str(item["key"]).casefold()
        assert not any(fragment in key for fragment in _SECRET_FRAGMENTS)
        assert item["secret"] is False
        assert item["value"] is not None or item["type"] == "str"


def test_admin_jobs_list_paginates(api_client: TestClient, admin_account: tuple[str, str]) -> None:
    headers = login(api_client, admin_account)
    prefix = f"test-admin-{uuid.uuid4().hex}"
    queue_ids: list[int] = []
    try:
        for index in range(3):
            enqueued = api_client.post(
                "/api/v1/admin/jobs",
                json={
                    "name": "system.reindex",
                    "dedupe_key": f"{prefix}-{index}",
                },
                headers=headers,
            )
            assert enqueued.status_code == 200, enqueued.text
            queue_ids.append(int(enqueued.json()["id"]))
        first = api_client.get(
            "/api/v1/admin/jobs",
            params={"job": "system.reindex", "state": "pending", "limit": 2},
        )
        assert first.status_code == 200, first.text
        body = first.json()
        assert len(body["items"]) == 2
        assert body["next_cursor"]
        names = {item["name"] for item in body["descriptors"]}
        assert names == {"system.reindex"}
        assert "queue_counts" in body
        assert "runs" in body
        second = api_client.get(
            "/api/v1/admin/jobs",
            params={
                "job": "system.reindex",
                "state": "pending",
                "limit": 2,
                "cursor": body["next_cursor"],
            },
        )
        assert second.status_code == 200, second.text
        first_ids = {item["id"] for item in body["items"]}
        second_ids = {item["id"] for item in second.json()["items"]}
        assert first_ids.isdisjoint(second_ids)
        assert queue_ids[0] in first_ids | second_ids
    finally:
        for queue_id in queue_ids:
            _cancel_queue(api_client, headers, queue_id)


def test_admin_jobs_enqueue_cancel_retry(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    dedupe = f"test-retry-{uuid.uuid4().hex}"
    enqueued = api_client.post(
        "/api/v1/admin/jobs",
        json={"name": "system.reindex", "dedupe_key": dedupe},
        headers=headers,
    )
    assert enqueued.status_code == 200, enqueued.text
    queue_id = int(enqueued.json()["id"])
    cancelled = api_client.post(f"/api/v1/admin/jobs/{queue_id}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled"
    retried = api_client.post(f"/api/v1/admin/jobs/{queue_id}/retry", headers=headers)
    assert retried.status_code == 200, retried.text
    assert retried.json()["state"] == "pending"
    _cancel_queue(api_client, headers, queue_id)


def test_admin_restart_enqueues_without_killing_process(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    forbidden = api_client.post(
        "/api/v1/admin/jobs",
        json={"name": "system.restart"},
        headers=headers,
    )
    assert forbidden.status_code == 400
    assert forbidden.json()["error"]["code"] == "invalid_job"
    restarted = api_client.post(
        "/api/v1/admin/restart",
        json={"confirm": "restart"},
        headers=headers,
    )
    assert restarted.status_code == 200, restarted.text
    body = restarted.json()
    assert body["job_name"] == "system.restart"
    assert body["state"] in {"pending", "running"}
    assert "restart_strategy" in body
    assert api_client.get("/health").status_code == 200
    _cancel_queue(api_client, headers, int(body["queue_id"]))


def test_admin_job_queue_detail(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    dedupe = f"test-queue-detail-{uuid.uuid4().hex}"
    payload = {"marker": dedupe}
    enqueued = api_client.post(
        "/api/v1/admin/jobs",
        json={"name": "system.reindex", "dedupe_key": dedupe, "payload": payload},
        headers=headers,
    )
    assert enqueued.status_code == 200, enqueued.text
    queue_id = int(enqueued.json()["id"])
    try:
        missing = api_client.get("/api/v1/admin/jobs/queue/999999999", headers=headers)
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        detail = api_client.get(f"/api/v1/admin/jobs/queue/{queue_id}", headers=headers)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["id"] == queue_id
        assert body["job_name"] == "system.reindex"
        assert body["state"] == "pending"
        assert body["payload"]["marker"] == dedupe
        assert "last_error" in body
        assert body["last_error"] is None
        assert body["dedupe_key"] == dedupe
    finally:
        _cancel_queue(api_client, headers, queue_id)


async def test_admin_job_run_detail(
    api_client: TestClient,
    admin_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    from meridian.core.clock import get_clock
    from meridian.db.models.jobs import JobQueueItem, JobRun
    from meridian.db.types import JobRunStatus, JobState, JobTrigger

    headers = login(api_client, admin_account)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    queue_id: int | None = None
    run_id: int | None = None
    try:
        now = get_clock().now()
        async with session_scope(factory) as session:
            item = JobQueueItem(
                job_name="system.reindex",
                payload={"note": "run-detail"},
                dedupe_key=f"test-run-detail-{uuid.uuid4().hex}",
                state=JobState.DONE,
                attempts=1,
                max_attempts=3,
                run_after=now,
                last_error=None,
                enqueued_by="test",
            )
            session.add(item)
            await session.flush()
            queue_id = item.id
            run = JobRun(
                job_name="system.reindex",
                queue_id=item.id,
                trigger=JobTrigger.MANUAL,
                status=JobRunStatus.FAILED,
                attempt=1,
                started_at=now,
                heartbeat_at=now,
                worker_id="test-run-detail",
                progress={"step": 1, "total": 3},
                checkpoint={"cursor": "abc"},
                stats={"rows": 7},
                error="boom-full-error-text",
            )
            session.add(run)
            await session.flush()
            run_id = run.id

        assert run_id is not None
        missing = api_client.get("/api/v1/admin/jobs/runs/999999999", headers=headers)
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        detail = api_client.get(f"/api/v1/admin/jobs/runs/{run_id}", headers=headers)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["id"] == run_id
        assert body["job_name"] == "system.reindex"
        assert body["queue_id"] == queue_id
        assert body["progress"] == {"step": 1, "total": 3}
        assert body["checkpoint"] == {"cursor": "abc"}
        assert body["stats"] == {"rows": 7}
        assert body["error"] == "boom-full-error-text"
        assert body["worker_id"] == "test-run-detail"
    finally:
        await engine.dispose()


async def test_admin_job_detail_hides_hidden_unless_include_hidden(
    api_client: TestClient,
    admin_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    from meridian.core.clock import get_clock
    from meridian.core.errors import UnknownJobError
    from meridian.core.job_registry import JOBS, JobDescriptor, register
    from meridian.db.models.jobs import JobQueueItem, JobRun
    from meridian.db.types import JobRunStatus, JobState, JobTrigger

    hidden_name = "test.admin_detail_hidden"
    try:
        JOBS.get(hidden_name)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=hidden_name,
                title="admin detail hidden",
                description="hidden job for admin detail visibility",
                hidden=True,
            )
        )

    headers = login(api_client, admin_account)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    queue_id: int | None = None
    run_id: int | None = None
    try:
        now = get_clock().now()
        async with session_scope(factory) as session:
            item = JobQueueItem(
                job_name=hidden_name,
                payload={"secret": True},
                dedupe_key=f"test-hidden-detail-{uuid.uuid4().hex}",
                state=JobState.DONE,
                attempts=1,
                max_attempts=3,
                run_after=now,
                enqueued_by="test",
            )
            session.add(item)
            await session.flush()
            queue_id = item.id
            run = JobRun(
                job_name=hidden_name,
                queue_id=item.id,
                trigger=JobTrigger.MANUAL,
                status=JobRunStatus.SUCCEEDED,
                attempt=1,
                started_at=now,
                heartbeat_at=now,
                worker_id="test-hidden-detail",
            )
            session.add(run)
            await session.flush()
            run_id = run.id

        assert queue_id is not None and run_id is not None

        queue_hidden = api_client.get(f"/api/v1/admin/jobs/queue/{queue_id}", headers=headers)
        assert queue_hidden.status_code == 404
        assert queue_hidden.json()["error"]["code"] == "not_found"

        run_hidden = api_client.get(f"/api/v1/admin/jobs/runs/{run_id}", headers=headers)
        assert run_hidden.status_code == 404
        assert run_hidden.json()["error"]["code"] == "not_found"

        queue_ok = api_client.get(
            f"/api/v1/admin/jobs/queue/{queue_id}",
            params={"include_hidden": "true"},
            headers=headers,
        )
        assert queue_ok.status_code == 200, queue_ok.text
        assert queue_ok.json()["job_name"] == hidden_name
        assert queue_ok.json()["payload"]["secret"] is True

        run_ok = api_client.get(
            f"/api/v1/admin/jobs/runs/{run_id}",
            params={"include_hidden": "true"},
            headers=headers,
        )
        assert run_ok.status_code == 200, run_ok.text
        assert run_ok.json()["job_name"] == hidden_name
    finally:
        await engine.dispose()
