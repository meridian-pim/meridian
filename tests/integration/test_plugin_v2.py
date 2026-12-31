"""验证隔离插件的目录发现、用户授权、幂等导入和设备查询。"""

import asyncio
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from meridian.api.v1.plugins import sync_plugin
from meridian.core.config import Settings
from meridian.core.errors import NotFoundError
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.plugin_storage import PluginStorage, UserPluginRunState, UserPluginStorage
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.tasks.schemas import PartialFields
from meridian.jobs.context import JobContext
from meridian.main import create_app
from meridian.plugins import execution
from meridian.plugins.context import clear_plugin_enabled_cache
from meridian.plugins.declarations import grant_key, read_declaration
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.operations import PluginInstanceStorage, PluginUserOperations
from meridian.plugins.sdk import PluginHost
from meridian.plugins.worker import invoke
from tests.integration.conftest import csrf_headers, login
from tests.integration.test_plugin_settings import admin_account as admin_account
from tests.integration.test_plugin_worker import make_env

pytestmark = pytest.mark.integration
SDK = Path(__file__).resolve().parents[2] / "sdk"


@pytest.fixture
def agenda(
    tmp_path: Path, integration_settings: Settings, migrated_database: None
) -> Iterator[Path]:
    root = tmp_path / ("agenda_2__" + uuid.uuid4().hex[:8])
    shutil.copytree(SDK / "examples/agenda", root)
    site = make_env(root)
    shutil.copytree(SDK / "src/meridian_sdk", site / "meridian_sdk")
    metadata = site / "meridian_sdk-2.0.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Name: meridian-sdk\nVersion: 2.0.0\n")
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "meridian.toml").write_text(
        'name="broken"\nsdk=">=3.0.0,<4.0.0"\nversion="1.0.0"\nscopes=["user"]'
    )
    (broken / "__init__.py").write_text('raise SystemExit("禁止在宿主导入")')
    yield root
    reset_loaded_plugins()
    clear_plugin_enabled_cache()

    async def cleanup() -> None:
        # 轮换测试会扫描所有密文，不将本例的随机插件和凭据留给下个用例。
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as session:
                await session.execute(
                    delete(AppSetting).where(
                        AppSetting.key.startswith(f"plugin.{root.name}.", autoescape=True)
                    )
                )
                for table in (
                    PluginStorage,
                    UserPluginSetting,
                    UserPluginStorage,
                    UserPluginRunState,
                ):
                    await session.execute(delete(table).where(table.plugin_id == root.name))
        finally:
            await engine.dispose()

    asyncio.run(cleanup())


def test_user_flow(
    monkeypatch: pytest.MonkeyPatch,
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    admin_account: tuple[str, str],
) -> None:
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    monkeypatch.setattr(
        "meridian.main.create_engine",
        lambda settings, **kw: create_engine(settings, pool_size=1, max_overflow=0),
    )
    app = create_app(settings)
    assert "不在声明的兼容范围内" in app.state.plugins.unavailable["broken"]
    assert agenda.name in app.state.plugins.ids()
    base = f"/api/v1/plugins/{agenda.name}"
    admin = f"/api/v1/admin/plugins/{agenda.name}/settings"
    with TestClient(app) as client:
        headers = login(client, admin_account)
        res = client.patch(
            admin, headers=headers, json={"items": [{"key": "sdk_policy", "value": "强制开启"}]}
        )
        assert res.status_code == 200, res.text
        headers = login(client, api_account)
        assert (
            client.patch(base + "/enabled", headers=headers, json={"enabled": False}).status_code
            >= 400
        )
        assert client.post(base + "/sync", headers=headers).status_code == 403
        entry = next(
            v for v in client.get("/api/v1/plugins").json()["items"] if v["id"] == agenda.name
        )
        assert entry["forced"] and entry["enabled"] and entry["requires_authorization"]
        cal = client.post("/api/v1/calendars", headers=headers, json={"name": "Tasks"}).json()["id"]
        fields = client.get(base + "/settings").json()["items"]
        grant = next(f["key"] for f in fields if f["key"].startswith("sdk_grant_"))
        config = [{"key": grant, "value": True}, {"key": "sdk_calendar", "value": cal}]
        res = client.patch(base + "/settings", headers=headers, json={"items": config})
        assert res.status_code == 200, res.text
        for _ in range(2):
            sync = client.post(base + "/sync", headers=headers)
            assert not sync.json()["requires_authorization"]
            assert sync.json()["run_state"]["counts"] == {"processed": 1}, sync.text
        tokens = "/api/v1/me/plugin-api-tokens"
        issued = client.post(
            tokens, headers=headers, json={"label": "phone", "scopes": [agenda.name + ".status"]}
        )
        assert issued.status_code == 201, issued.text
        bearer = {"Authorization": "Bearer " + issued.json()["token"]}
        query = base + "/query/status"
        r = client.post(query, headers=bearer, json={})
        assert r.status_code == 200, r.text
        assert r.json()["task"] > 0
        assert client.post(query, headers=headers, json={}).status_code == 401
        headers = login(client, other_api_account)
        assert (
            client.patch(base + "/settings", headers=headers, json={"items": config}).status_code
            >= 400
        )
        headers = login(client, api_account)
        client.patch(
            base + "/settings", headers=headers, json={"items": [{"key": grant, "value": False}]}
        ).raise_for_status()
        assert client.post(query, headers=bearer, json={}).status_code == 403
        assert client.post(base + "/sync", headers=headers).status_code == 403
        entry = next(
            v for v in client.get("/api/v1/plugins").json()["items"] if v["id"] == agenda.name
        )
        assert entry["forced"] and entry["enabled"] and entry["requires_authorization"]


def test_removed_and_admin(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    admin_account: tuple[str, str],
) -> None:
    """管理入口只接收实例配置，卸载后显式清理才移除全部配置。"""
    manifest = agenda / "meridian.toml"
    manifest.write_text(
        manifest.read_text().replace('["user"]', '["user","admin"]')
        + '\n[[settings]]\nkey="notice"\nscope="admin"\ndescription="管理备注"\ndefault="example"\n'
    )
    with (agenda / "plugin.py").open("a") as f:
        f.write("""
def run_admin(ctx):
    assert ctx.settings=={"notice":"example"}
    ctx.set("runs",ctx.get("runs",0)+1)
    return {"runs":ctx.get("runs")}
""")
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    admin_path = f"/api/v1/admin/plugins/{agenda.name}"
    user_path = f"/api/v1/plugins/{agenda.name}"
    with TestClient(create_app(settings)) as client:
        h = login(client, api_account)
        assert client.post(admin_path + "/run", headers=h).status_code == 403
        client.patch(
            user_path + "/settings",
            headers=h,
            json={"items": [{"key": "title", "value": "personal"}]},
        ).raise_for_status()
        h = login(client, admin_account)
        assert client.post(admin_path + "/run", headers=h).json() == {"runs": 1}
        client.patch(
            admin_path + "/settings",
            headers=h,
            json={"items": [{"key": "notice", "value": "changed"}]},
        ).raise_for_status()
        assert client.delete(admin_path + "/configuration", headers=h).status_code == 404
    missing = agenda.with_name(".removed")
    agenda.rename(missing)
    safe = settings.model_copy(update={"meridian_plugins_safe_mode": True})
    with TestClient(create_app(safe)) as client:
        h = login(client, admin_account)
        assert client.delete(admin_path + "/configuration", headers=h).status_code == 404
    with TestClient(create_app(settings)) as client:
        h = login(client, api_account)
        assert client.delete(admin_path + "/configuration", headers=h).status_code == 403
        h = login(client, admin_account)
        records = client.get("/api/v1/admin/plugins").json()
        assert "broken" in records["unavailable"]
        assert [r["id"] for r in records["removed"]] == [agenda.name]
        assert client.delete(admin_path + "/configuration", headers=h).status_code == 204
        assert not client.get("/api/v1/admin/plugins").json()["removed"]
    missing.rename(agenda)
    with TestClient(create_app(settings)) as client:
        h = login(client, admin_account)
        assert client.post(admin_path + "/run", headers=h).json() == {"runs": 2}
        login(client, api_account)
        assert not any(e["overridden"] for e in client.get(user_path + "/settings").json()["items"])


async def test_scheduled_connections(
    monkeypatch: pytest.MonkeyPatch,
    agenda: Path,
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    """同名远端标识跨用户和连接隔离，单个用户崩溃回滚并允许其他用户继续。"""
    (agenda / "meridian.toml").write_text("""
name="connect"
version="1.0.0"
sdk=">=2.0.0,<3.0.0"
scopes=["user","global"]
permissions=["tasks.write","events.write","events.read"]
interval=300
[[connections]]
name="office"
description="工作"
shared=true
[[connections]]
name="home"
description="个人"
[[settings]]
key="fail"
description="模拟失败"
default=false
""")
    (agenda / "plugin.py").write_text("""
import os
from datetime import date,datetime,UTC
def run_global(ctx):
    assert not ctx.connections
    ctx.set("state","running")
    return {}
def sync(ctx):
    assert ctx.connections["office"].credential=="common"
    assert ctx.get("state") is None
    for key in ("home","office"):
        ctx.import_task("identical",ctx.connections[key].account,connection=key)
    ctx.import_event("event","demo",date(2026,8,17),connection="home")
    events=ctx.occurrences("events",datetime(2026,8,15,tzinfo=UTC),datetime(2026,8,20,tzinfo=UTC))
    assert len(events)==1
    if ctx.settings["fail"]:
        with open("retry_marker","a") as log: log.write("1")
        os._exit(1)
    ctx.set("state",ctx.connections["home"].account)
    return {"connections":2}
""")
    registry = load_plugins(extra_dir=agenda.parent)
    plugin = registry.plugins[agenda.name]
    service = PluginSettingsService()
    grant = grant_key(plugin.module)
    factory_engine = create_engine(integration_settings)
    factory = create_session_factory(factory_engine)
    host = PluginHost(agenda.name, runtime_settings)
    records = []
    try:
        async with session_scope(factory) as session:
            await service.patch_admin(
                session,
                agenda.name,
                [
                    ("sdk_office_endpoint", "https://example.invalid", False),
                    ("sdk_office_credential", "common", False),
                    ("sdk_office_account", "shared", False),
                ],
                actor_id=None,
            )
            for i in range(3):
                row = User(username=uuid.uuid4().hex, display_name="worker", password_hash="unused")
                session.add(row)
                await session.flush()
                cal = await host.collections.create(
                    session, row.id, name="test", kind="calendar", writable=True
                )
                await service.set_user_enabled(session, agenda.name, row.id, enabled=True)
                await service.patch_user(
                    session,
                    agenda.name,
                    [
                        (grant, True, False),
                        ("sdk_calendar", cal.id, False),
                        ("sdk_office_active", True, False),
                        ("sdk_home_active", True, False),
                        ("sdk_home_account", row.username, False),
                        ("sdk_home_credential", "dummy-private", False),
                        ("sdk_home_endpoint", "https://example.invalid", False),
                        ("fail", i == 2, False),
                    ],
                    user_id=row.id,
                )
                records.append((row.id, cal.id, row.username))
            await service.patch_admin(
                session,
                agenda.name,
                [("sdk_audience", ",".join(str(row[0]) for row in records), False)],
                actor_id=None,
            )
        job = Mock(spec=JobContext)
        job.session = lambda: session_scope(factory)
        job.runtime = runtime_settings
        job.should_cancel = AsyncMock(return_value=False)
        attempts: list[int] = []
        for registration in reversed(plugin.context.jobs):
            if registration.descriptor.name.endswith(".user"):
                # 在首个用户处理中用真实任务超时取消。下一批不能在同一慢用户上无限重试。
                async def slow_user(job: JobContext, plugin: Any, user: Any) -> None:
                    attempts.append(user.user_id)
                    if len(attempts) == 1:
                        deadline.reschedule(asyncio.get_running_loop().time())
                        await asyncio.Event().wait()

                with monkeypatch.context() as patch:
                    patch.setattr("meridian.plugins.isolated._scheduled_user", slow_user)
                    with pytest.raises(TimeoutError):
                        async with asyncio.timeout(None) as deadline:
                            await registration.handler(job)
                    await registration.handler(job)
                    assert attempts == [r[0] for r in reversed(records)]
                job.should_cancel = AsyncMock(side_effect=[False, False, True])
                await registration.handler(job)
                async with session_scope(factory) as session:
                    assert (
                        await PluginInstanceStorage(agenda.name).get(session, "sdk.schedule_cursor")
                        == records[-1][0]
                    )
                job.should_cancel = AsyncMock(return_value=False)
            await registration.handler(job)
        assert (agenda / "retry_marker").read_text() == "11"
        async with session_scope(factory) as session:
            assert (
                await PluginInstanceStorage(agenda.name).get(session, "global.state") == "running"
            )
            for i, (uid, cal_id, name) in enumerate(records):
                ops = PluginUserOperations(host.for_user(uid))
                status = await ops.get_run_status(session)
                assert status and (status.error_code == "sync_failed") == (i == 2)
                assert await ops.storage.get(session, "user.state") == (None if i == 2 else name)
                assert await session.scalar(
                    select(func.count())
                    .select_from(DavResource)
                    .where(DavResource.collection_id == cal_id)
                ) == (0 if i == 2 else 3)
                stored = await session.scalar(
                    select(UserPluginSetting.value).where(
                        UserPluginSetting.plugin_id == agenda.name,
                        UserPluginSetting.user_id == uid,
                        UserPluginSetting.key == "sdk_home_credential",
                    )
                )
                assert stored and "dummy-private" not in str(stored)
            uid = records[0][0]
            for account, token, expected in [
                (records[0][2], "", "dummy-private"),
                ("changed", "", ""),
                ("new", "new-secret", "new-secret"),
            ]:
                entries = await service.patch_user(
                    session,
                    agenda.name,
                    [("sdk_home_account", account, False), ("sdk_home_credential", token, False)],
                    user_id=uid,
                )
                assert next(e.value for e in entries if e.key == "sdk_home_credential") == expected
            entries = await service.patch_admin(
                session,
                agenda.name,
                [("sdk_office_endpoint", "https://changed.invalid", False)],
                actor_id=None,
            )
            assert next(e.value for e in entries if e.key == "sdk_office_credential") == ""
            await service.patch_admin(
                session, agenda.name, [("sdk_audience", str(records[0][0]), False)], actor_id=None
            )
            assert await host.list_enabled_user_ids(session) == [records[0][0]]
            with pytest.raises(NotFoundError):
                await service.list_user(session, agenda.name, user_id=records[1][0])
    finally:
        await factory_engine.dispose()


def test_incomplete_directory(agenda: Path) -> None:
    """残缺部署、系统包继承、版本不匹配均不得进入同进程加载。"""
    cfg = agenda / ".venv/pyvenv.cfg"
    original = cfg.read_text()
    cfg.write_text("include-system-site-packages = true")
    registry = load_plugins(extra_dir=agenda.parent)
    assert "不继承系统包" in registry.unavailable[agenda.name]
    cfg.write_text(original)
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.0.1\n")
    assert "meridian-sdk 2.1.0" in load_plugins(extra_dir=agenda.parent).unavailable[agenda.name]
    (agenda / "meridian.toml").unlink()
    assert agenda.name in load_plugins(extra_dir=agenda.parent).unavailable


@pytest.mark.parametrize("revoke", ["grant", "account", "plugin"])
async def test_revoke_before_commit(
    agenda: Path,
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
    monkeypatch: pytest.MonkeyPatch,
    revoke: str,
) -> None:
    """子进程完成写入、宿主提交前从另一事务撤权，原生资源和映射一起回滚。"""
    plugin = load_plugins(extra_dir=agenda.parent).plugins[agenda.name]
    service = PluginSettingsService()
    grant = grant_key(plugin.module)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    host = PluginHost(agenda.name, runtime_settings)
    try:
        async with session_scope(factory) as session:
            row = User(username=uuid.uuid4().hex, display_name="worker", password_hash="unused")
            session.add(row)
            await session.flush()
            uid = row.id
            calendar = await host.collections.create(
                session, uid, name="test", kind="calendar", writable=True
            )
            cal = calendar.id
            await service.set_user_enabled(session, agenda.name, uid, enabled=True)
            await service.patch_user(
                session,
                agenda.name,
                [(grant, True, False), ("sdk_calendar", cal, False)],
                user_id=uid,
            )

        completed = False

        async def intercept(*args: Any, **kwargs: Any) -> dict[str, Any]:
            nonlocal completed
            result = await invoke(*args, **kwargs)
            async with session_scope(factory) as other:
                if revoke == "grant":
                    await service.patch_user(
                        other, agenda.name, [(grant, False, False)], user_id=uid
                    )
                elif revoke == "account":
                    account = await other.get(User, uid)
                    assert account
                    account.is_active = False
                else:
                    await service.patch_admin(
                        other, agenda.name, [("enabled", False, False)], actor_id=None
                    )
            completed = True
            return result

        monkeypatch.setattr(execution, "invoke", intercept)
        ops = PluginUserOperations(host.for_user(uid))
        callback = plugin.context.user_sync
        assert callback is not None
        try:
            async with session_scope(factory) as session:
                account = await session.get(User, uid)
                assert account
                request = Mock()
                request.state.runtime = runtime_settings
                response = await sync_plugin(agenda.name, request, session, account)
                assert response.run_state and response.run_state.error_code and revoke == "grant"
                assert response.requires_authorization
        except NotFoundError:
            assert revoke != "grant"
        assert completed
        async with session_scope(factory) as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(DavResource)
                    .where(DavResource.collection_id == cal)
                )
                == 0
            )
            if revoke == "grant":
                monkeypatch.setattr(execution, "invoke", invoke)
                await service.patch_user(session, agenda.name, [(grant, True, False)], user_id=uid)
                assert await ops.storage.get(session, "user.last_task") is None
                assert not (await ops.run_sync(session, runtime_settings, callback)).error_code
    finally:
        await engine.dispose()


async def test_mapped_changes_and_permission_upgrade(
    agenda: Path,
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    """升级需重新授权，回退不恢复旧授权。禁止删除本地改过的资源。"""
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    (agenda / "plugin.py").write_text("""
from datetime import UTC, datetime, date
def sync(ctx):
    if not ctx.get("created"):
        ctx.set("created",ctx.import_task("x","initial",due=date(2026,8,17)))
        ctx.import_task("y","other",due=date(2026,8,17))
        return {"created":2}
    assert ctx.rename_imported("tasks","x","overwrite") == "conflict"
    assert ctx.delete_imported("tasks","x") == "conflict"
    assert ctx.rename_imported("tasks","y","changed") == "applied"
    rows = ctx.occurrences("tasks",datetime(2026,8,14,tzinfo=UTC),datetime(2026,8,20,tzinfo=UTC))
    assert {row["summary"] for row in rows} == {"local","changed"}
    assert ctx.delete_imported("tasks","y") == "applied"
    assert ctx.delete_imported("tasks","y") == "missing"
    return {"removed":1}
""")
    service = PluginSettingsService()
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    host = PluginHost(agenda.name, runtime_settings)
    plugin = load_plugins(extra_dir=agenda.parent).plugins[agenda.name]
    grant = grant_key(plugin.module)
    try:
        async with session_scope(factory) as session:
            row = User(username=uuid.uuid4().hex, display_name="worker", password_hash="unused")
            session.add(row)
            await session.flush()
            uid = row.id
            cal = (
                await host.collections.create(
                    session, uid, name="test", kind="calendar", writable=True
                )
            ).id
            await service.set_user_enabled(session, agenda.name, uid, enabled=True)
            await service.patch_user(
                session,
                agenda.name,
                [(grant, True, False), ("sdk_calendar", cal, False)],
                user_id=uid,
            )
        ops = PluginUserOperations(host.for_user(uid))
        async with session_scope(factory) as session:
            callback = plugin.context.user_sync
            assert callback is not None
            assert (await ops.run_sync(session, runtime_settings, callback)).counts == {
                "created": 2
            }
            task_id = await ops.storage.get(session, "user.created")
        async with session_scope(factory) as session:
            await host.tasks.update(
                session, uid, task_id, PartialFields(summary="local"), as_writable=True
            )
        manifest.write_text(
            original.replace('["tasks.write"]', '["tasks.write","tasks.read","tasks.delete"]')
        )
        plugin = load_plugins(extra_dir=agenda.parent).plugins[agenda.name]
        new_grant = grant_key(plugin.module)
        assert grant != new_grant
        async with session_scope(factory) as session:
            assert (await service.get_user_values(session, agenda.name, uid))[new_grant] is False
            await service.patch_user(session, agenda.name, [(new_grant, True, False)], user_id=uid)
        async with session_scope(factory) as session:
            callback = plugin.context.user_sync
            assert callback is not None
            assert (await ops.run_sync(session, runtime_settings, callback)).counts == {
                "removed": 1
            }
        async with session_scope(factory) as session:
            remaining = await session.scalars(
                select(DavResource.id).where(
                    DavResource.collection_id == cal, DavResource.deleted_at.is_(None)
                )
            )
            assert list(remaining) == [task_id]
            await service.patch_user(session, agenda.name, [(new_grant, False, False)], user_id=uid)
        manifest.write_text(original)
        load_plugins(extra_dir=agenda.parent)
        async with session_scope(factory) as session:
            assert (await service.get_user_values(session, agenda.name, uid))[grant] is False
    finally:
        await engine.dispose()


def test_new_entry_requires_updated_wheel_and_valid_form(agenda: Path) -> None:
    """拒绝旧 worker 与新入口混装。错误表单仅影响本插件。"""
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    manifest.write_text(
        original + '\n[reminder]\nname="delivery"\ntitle="测试"\ndescription="发送提醒"\n'
    )
    assert "2.1.0" in load_plugins(extra_dir=agenda.parent).unavailable[agenda.name]
    manifest.write_text(
        original
        + '\n[[settings]]\nkey="toggle"\ndescription="无效引用"\nvisible_when_key="missing"\nvisible_when_equals=true\n'
    )
    assert agenda.name in load_plugins(extra_dir=agenda.parent).unavailable
    manifest.write_text(original)
    assert agenda.name in load_plugins(extra_dir=agenda.parent).ids()


def test_long_connection_and_secret_binding(agenda: Path) -> None:
    """连接槽复合键可超过 48 字符。凭据只能绑定到无内置值的字段。"""
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    manifest.write_text(
        original + '\n[[connections]]\nname="' + "a" * 48 + '"\ndescription="长连接名"\n'
    )
    assert agenda.name in load_plugins(extra_dir=agenda.parent).ids()
    manifest.write_text(
        original
        + """
[[settings]]
key="server"
description="服务地址"
default="https://example.invalid"
[[settings]]
key="credential"
description="凭据"
secret=true
bound_to=["server"]
"""
    )
    assert agenda.name in load_plugins(extra_dir=agenda.parent).unavailable


async def test_revoked_stream_cannot_steal_reminder() -> None:
    """已撤权流不会提前确认或占用队首，有效设备仍可收取。"""
    from contextlib import aclosing

    from meridian.plugins.device import _reminder_stream
    from meridian.plugins.device_broker import ReminderBroker

    broker = ReminderBroker()
    task = asyncio.create_task(
        broker.deliver(
            user_id=7, notification_id="n", type_id="test", title="提醒", body="摘要", tag=None
        )
    )
    expired = _reminder_stream(7, broker, AsyncMock(return_value=False))
    active = _reminder_stream(7, broker, AsyncMock(return_value=True))
    try:
        async with aclosing(expired), aclosing(active):
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(anext(expired), 2)
            assert not await broker.acknowledge(7, "n")
            assert "id: n" in await asyncio.wait_for(anext(active), 2)
            assert await broker.acknowledge(7, "n")
            await asyncio.wait_for(task, 2)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.fixture
def timer_client(agenda: Path, integration_settings: Settings) -> Iterator[TestClient]:
    """实际加载 v2 解析器，使用仓内 SDK 源码和无系统包的独立解释器。"""
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata = (
        metadata.parent.rename(metadata.parent.with_name("meridian_sdk-2.1.0.dist-info"))
        / "METADATA"
    )
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    manifest = agenda / "meridian.toml"
    manifest.write_text("timer_write=true\n" + manifest.read_text().replace("2.0.0", "2.1.0"))
    with (agenda / "plugin.py").open("a") as plugin:
        plugin.write("""
def timer_batch(ctx, payload):
    assert type(ctx) is QueryContext
    return {"items": payload["operations"]}
""")
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    app = create_app(settings)
    assert agenda.name in app.state.plugins.ids(), app.state.plugins.unavailable
    with TestClient(app) as client:
        yield client


def _issue_device(client: TestClient, headers: dict[str, str], scope: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/me/plugin-api-tokens",
        headers=headers,
        json={
            "label": "synthetic device",
            "scopes": [scope],
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def _authorize_timer(
    client: TestClient, agenda: Path, account: tuple[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    base = "/api/v1/plugins/" + agenda.name
    headers = login(client, account)
    client.patch(base + "/enabled", headers=headers, json={"enabled": True}).raise_for_status()
    fields = client.get(base + "/settings").json()["items"]
    grant = next(f["key"] for f in fields if f["key"].startswith("sdk_grant_"))
    calendar = client.post("/api/v1/calendars", headers=headers, json={"name": "Sync"}).json()["id"]
    client.patch(
        base + "/settings",
        headers=headers,
        json={"items": [{"key": grant, "value": True}, {"key": "sdk_calendar", "value": calendar}]},
    ).raise_for_status()
    sync = client.post(base + "/sync", headers=headers)
    assert sync.json()["run_state"]["counts"] == {"processed": 1}, sync.text
    token = _issue_device(client, headers, agenda.name + ".timer.write")
    assert client.get(base + "/write/conflicts", headers=token).status_code == 403
    client.patch(
        base + "/settings",
        headers=headers,
        json={"items": [{"key": "sdk_timer_write", "value": True}]},
    ).raise_for_status()
    return headers, token


def _intent(op: str, action: str, version: int, minute: int, **changes: object) -> dict[str, Any]:
    return {
        "op_id": op,
        "remote": "demo-1",
        "link_id": "chain",
        "action": action,
        "expected_version": version,
        "at": f"2024-03-01T12:{minute:02}:00.123456+08:00",
        **changes,
    }


def _send_timer(
    client: TestClient, agenda: Path, token: dict[str, str], *operations: dict[str, Any]
) -> list[dict[str, Any]]:
    response = client.post(
        f"/api/v1/plugins/{agenda.name}/write/timer_batch",
        headers=token,
        json={"operations": list(operations)},
    )
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def test_timer_replay(timer_client: TestClient, agenda: Path, api_account: tuple[str, str]) -> None:
    """丢确认重试、碰撞、原时间、跨段版本、乱序与独立原生计时。"""
    from datetime import datetime

    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    time = "/api/v1/time-records"
    parallel = client.post(time, headers=headers, json={"description": "native"}).json()["id"]
    start = _intent("a", "start", 0, 1)
    (first,) = _send_timer(client, agenda, token, start)
    assert first["status"] == "committed" and first["version"] == 1
    assert first["origin"]["plugin_id"] == agenda.name
    duplicate, collision, order, missing, paused = _send_timer(
        client,
        agenda,
        token,
        start,
        _intent("a", "finish", 1, 2),
        _intent("b", "pause", 1, 0),
        _intent("c", "pause", 1, 3, remote="unmapped"),
        _intent("d", "pause", 1, 10),
    )
    assert duplicate == {**first, "status": "duplicate"}
    assert [r["reason"] for r in [collision, order, missing]] == [
        "op_id_reused",
        "out_of_order",
        "mapping_unavailable",
    ]
    assert paused["version"] == 2
    old = client.get(f"{time}/{first['record_id']}").json()
    assert old["paused"] and old["linked_resource_id"]
    assert datetime.fromisoformat(old["started_at"]) == datetime.fromisoformat(start["at"])
    assert datetime.fromisoformat(old["ended_at"]) == datetime.fromisoformat(
        _intent("d", "pause", 1, 10)["at"]
    )
    resumed, stale, ambiguous, finished = _send_timer(
        client,
        agenda,
        token,
        _intent("e", "resume", 2, 15),
        _intent("f", "pause", 2, 16),
        _intent("g", "stop", 3, 18),
        _intent("h", "finish", 3, 20),
    )
    assert resumed["version"] == 3 and finished["version"] == 4
    assert stale["reason"] == "version_mismatch" and ambiguous["reason"] == "ambiguous_stop"
    assert resumed["record_id"] != first["record_id"]
    segment = client.get(f"{time}/{resumed['record_id']}").json()
    assert datetime.fromisoformat(segment["started_at"]) == datetime.fromisoformat(
        _intent("e", "resume", 2, 15)["at"]
    )
    assert datetime.fromisoformat(segment["ended_at"]) == datetime.fromisoformat(
        _intent("h", "finish", 3, 20)["at"]
    )
    assert [r["id"] for r in client.get(time + "/running").json()] == [parallel]
    (repeat,) = _send_timer(client, agenda, token, _intent("a", "finish", 1, 2))
    assert repeat == collision
    pending = client.get(f"/api/v1/plugins/{agenda.name}/write/conflicts", headers=token).json()
    assert [r["op_id"] for r in pending["items"]] == ["a", "b", "c", "f", "g"]
    assert pending["items"][0]["intent"]["at"] == _intent("a", "finish", 1, 2)["at"]


def test_timer_authority(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """用户、设备、授权和映射分别隔离，拒绝借用查询、宿主只读权限或会话。"""
    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    base = "/api/v1/plugins/" + agenda.name
    write = base + "/write/timer_batch"
    conflicts = base + "/write/conflicts"
    start = _intent("a", "start", 0, 1)
    body = {"operations": [start]}
    read = _issue_device(client, headers, agenda.name + ".status")
    readonly = _issue_device(client, headers, "host:time.read")
    assert client.post(base + "/query/status", headers=read, json={}).status_code == 200
    assert client.post(base + "/query/status", headers=token, json={}).status_code == 403
    assert client.post(write, headers=headers, json=body).status_code == 401
    for restricted in (read, readonly):
        assert client.post(write, headers=restricted, json=body).status_code == 403
        assert client.get(conflicts, headers=restricted).status_code == 403
    for key in ("source", "user_id", "device_id", "plugin_id", "record_id", "origin"):
        assert (
            client.post(
                write, headers=token, json={"operations": [{**start, key: "fake"}]}
            ).status_code
            == 403
        )
    assert client.get("/api/v1/time-records/running").json() == []
    (created,) = _send_timer(client, agenda, token, start)
    other_device = _issue_device(client, headers, agenda.name + ".timer.write")
    busy, foreign = _send_timer(
        client,
        agenda,
        other_device,
        _intent("b", "start", 0, 2, link_id="competing"),
        _intent("c", "finish", 1, 3),
    )
    assert [busy["reason"], foreign["reason"]] == ["link_busy", "link_mismatch"]
    assert client.get(conflicts, headers=token).json()["items"] == []
    assert len(client.get(conflicts, headers=other_device).json()["items"]) == 2
    other_headers, other = _authorize_timer(client, agenda, other_api_account)
    assert client.get(conflicts, headers=other).json()["items"] == []
    (own,) = _send_timer(client, agenda, other, start)
    assert own["status"] == "committed" and own["record_id"] != created["record_id"]
    assert client.get(f"/api/v1/time-records/{created['record_id']}").status_code == 404
    assert (
        client.delete(
            f"/api/v1/me/plugin-api-tokens/{own['origin']['device_id']}", headers=other_headers
        ).status_code
        == 204
    )
    assert client.post(write, headers=other, json=body).status_code == 401
    headers = login(client, api_account)
    fields = client.get(base + "/settings").json()["items"]
    grant = next(f["key"] for f in fields if f["key"].startswith("sdk_grant_"))
    for key in ("sdk_timer_write", grant):
        client.patch(
            base + "/settings", headers=headers, json={"items": [{"key": key, "value": False}]}
        ).raise_for_status()
        assert client.post(write, headers=token, json=body).status_code == 403
        assert client.get(conflicts, headers=other_device).status_code == 403
        client.patch(
            base + "/settings", headers=headers, json={"items": [{"key": key, "value": True}]}
        ).raise_for_status()
    assert [r["id"] for r in client.get("/api/v1/time-records/running").json()] == [
        created["record_id"]
    ]


def test_timer_concurrency_and_native_change(
    timer_client: TestClient, agenda: Path, api_account: tuple[str, str]
) -> None:
    """并发丢确认只有一条工时。已从网页停止后，设备不得认领其他运行段。"""
    from concurrent.futures import ThreadPoolExecutor

    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    time = "/api/v1/time-records"
    op = _intent("one", "start", 0, 1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(_send_timer, client, agenda, token, op) for _ in range(2)]
        results = [f.result(timeout=20)[0] for f in attempts]
    assert sorted(r["status"] for r in results) == ["committed", "duplicate"]
    rid = results[0]["record_id"]
    assert [r["id"] for r in client.get(time + "/running").json()] == [rid]
    client.patch(
        f"{time}/{rid}", headers=headers, json={"ended_at": "2024-03-01T12:02:00+08:00"}
    ).raise_for_status()
    native = client.post(time, headers=headers, json={"description": "native"}).json()["id"]
    (conflict,) = _send_timer(client, agenda, token, _intent("two", "finish", 1, 4))
    assert conflict["reason"] == "native_changed"
    assert [r["id"] for r in client.get(time + "/running").json()] == [native]


def test_timer_ambiguous_batch_and_rollback(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同批争抢不选赢家；写入后、提交前失败要同时撤回回执和工时。"""
    from meridian.domain.plugin_api_tokens.service import PluginApiTokenService

    client = timer_client
    _, token = _authorize_timer(client, agenda, api_account)
    start = _intent("open", "start", 0, 4)
    with monkeypatch.context() as patch:
        patch.setattr(PluginApiTokenService, "is_active", AsyncMock(return_value=False))
        assert (
            client.post(
                f"/api/v1/plugins/{agenda.name}/write/timer_batch",
                headers=token,
                json={"operations": [start]},
            ).status_code
            == 403
        )
    assert client.get("/api/v1/time-records/running").json() == []
    left, invalid, right = _send_timer(
        client,
        agenda,
        token,
        _intent("s1", "start", 0, 1),
        _intent("bad", "finish", 9, 2),
        _intent("s2", "start", 0, 3, link_id="two"),
    )
    assert left["reason"] == right["reason"] == "ambiguous_batch"
    assert invalid["reason"] == "no_active_link"
    assert client.get("/api/v1/time-records/running").json() == []
    for n, actions in enumerate([("finish", "pause"), ("pause", "finish")]):
        disputed = _send_timer(
            client,
            agenda,
            token,
            _intent(f"begin{n}", "start", 0, 1),
            _intent(f"first{n}", actions[0], 1, 2),
            _intent(f"second{n}", actions[1], 1, 3),
            _intent(f"other{n}", "start", 0, 4, link_id="two"),
        )
        assert disputed[0]["reason"] == disputed[-1]["reason"] == "ambiguous_batch"
        assert all(item["status"] == "conflict" for item in disputed)
        assert client.get("/api/v1/time-records/running").json() == []
    committed, pause, finish = _send_timer(
        client, agenda, token, start, _intent("p", "pause", 1, 5), _intent("f", "finish", 1, 6)
    )
    assert committed["status"] == "committed"
    assert pause["reason"] == finish["reason"] == "ambiguous_batch"
    assert [r["id"] for r in client.get("/api/v1/time-records/running").json()] == [
        committed["record_id"]
    ]


def test_timer_source_and_mapped_revision(
    timer_client: TestClient, agenda: Path, api_account: tuple[str, str]
) -> None:
    """伪造连接、漂移映射不能接管已有工时。暂停后明确结束保留截断点。"""
    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    base = f"/api/v1/plugins/{agenda.name}/write"
    wrong, start, pause, finish = _send_timer(
        client,
        agenda,
        token,
        _intent("wrong", "start", 0, 1, connection="other"),
        _intent("a", "start", 0, 2),
        _intent("b", "pause", 1, 3),
        _intent("c", "finish", 2, 5),
    )
    assert wrong["reason"] == "source_unavailable"
    assert [r["version"] for r in (start, pause, finish)] == [1, 2, 3]
    time = "/api/v1/time-records"
    segment = client.get(f"{time}/{start['record_id']}").json()
    assert not segment["paused"] and segment["ended_at"].startswith("2024-03-01T04:03:00")
    reused, new, done, following, closed = _send_timer(
        client,
        agenda,
        token,
        _intent("again", "start", 0, 6),
        _intent("fresh", "start", 0, 7, link_id="next"),
        _intent("done", "finish", 1, 8, link_id="next"),
        _intent("more", "start", 0, 9, link_id="later"),
        _intent("close", "finish", 1, 10, link_id="later"),
    )
    assert reused["reason"] == "link_reused"
    assert new["version"] == following["version"] == 1
    assert done["version"] == closed["version"] == 2
    task = f"/api/v1/tasks/{segment['linked_resource_id']}"
    client.patch(task, headers=headers, json={"summary": "Native edit"}).raise_for_status()
    (stale,) = _send_timer(client, agenda, token, _intent("d", "start", 0, 6, link_id="second"))
    assert stale["reason"] == "mapping_unavailable"
    assert client.get(time + "/running").json() == []
    assert (
        client.get(
            base + "/conflicts", headers=token, params={"after": reused["conflict_id"]}
        ).json()["items"][0]["op_id"]
        == "d"
    )
    assert client.post(
        base + "/timer_batch",
        headers=token,
        json={"operations": [_intent("bad", "start", 0, 7, at="2024-03-01T12:07:00")]},
    ).status_code in {400, 422}


def test_timer_manual_decision(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """暂停先到，再从本人网页并发确认。旧回执编号不改变后续联动版本。"""
    from concurrent.futures import ThreadPoolExecutor

    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    base = "/api/v1/time-records"
    web = base + "/conflicts"
    device = f"/api/v1/plugins/{agenda.name}/write/conflicts"
    native = client.post(base, headers=headers, json={"description": "parallel"}).json()["id"]
    pause = _intent("pause", "pause", 1, 5)
    (pending,) = _send_timer(client, agenda, token, pause)
    assert pending["reason"] == "no_active_link"
    assert client.get(web).json()["items"][0]["blocked"] == "no_active_link"
    (start,) = _send_timer(client, agenda, token, _intent("start", "start", 0, 2))
    view = client.get(web).json()
    row = view["items"][0]
    assert row["blocked"] is None and row["task"] and row["task"] == view["current"]["task"]
    assert row["plugin_id"] == agenda.name and row["expected_version"] == 1
    assert "intent" not in row and "mra_" not in str(view)
    url = f"{web}/{row['id']}"
    body = {"decision": "apply", "revision": row["revision"]}
    assert client.post(url, json=body).status_code == 403
    for pat in (token, _issue_device(client, headers, "host:time.write")):
        assert client.get(web, headers=pat).status_code == 401
        assert client.post(url, headers=pat, json=body).status_code == 401
    other = login(client, other_api_account)
    assert client.get(web).json()["items"] == []
    assert client.post(url, headers=other, json=body).status_code == 404
    headers = login(client, api_account)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(client.post, url, headers=headers, json=body) for _ in range(2)]
        replies = [f.result(timeout=20) for f in attempts]
    assert [r.status_code for r in replies] == [200, 200]
    result = replies[0].json()
    assert result == replies[1].json()
    assert result["version"] == 2 and result["record_id"] == start["record_id"]
    assert client.post(url, headers=headers, json={**body, "decision": "keep"}).status_code == 409
    assert client.get(web).json()["items"] == []
    assert client.get(web + "?resolved=true").json()["items"][0]["resolution"] == result
    assert client.get(device, headers=token).json()["items"] == []
    detail = client.get(device, headers=token, params={"conflict_id": row["id"]}).json()["items"][0]
    device_result = {**result, "record_id_text": str(result["record_id"])}
    assert detail["resolution"] == device_result
    (retry,) = _send_timer(client, agenda, token, pause)
    assert retry == {**pending, "resolution": device_result}
    assert [r["id"] for r in client.get(base + "/running").json()] == [native]
    (resume,) = _send_timer(client, agenda, token, _intent("resume", "resume", 2, 8))
    assert resume["version"] == 3
    assert client.post(url, headers=headers, json=body).json() == result
    assert {r["id"] for r in client.get(base + "/running").json()} == {native, resume["record_id"]}


def test_timer_manual_guards(
    timer_client: TestClient, agenda: Path, api_account: tuple[str, str]
) -> None:
    """旧页面、歧义、撤权都不能覆盖，保留现状只关闭本条。"""
    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    web = "/api/v1/time-records/conflicts"
    pause = _intent("pause", "pause", 1, 5)
    stop = _intent("stop", "stop", 1, 6)
    _send_timer(client, agenda, token, pause, stop)
    old = client.get(web).json()["items"][0]
    (start,) = _send_timer(client, agenda, token, _intent("start", "start", 0, 2))
    current, ambiguous = client.get(web).json()["items"]

    def choose(row: dict[str, Any], decision: str) -> Any:
        return client.post(
            f"{web}/{row['id']}",
            headers=headers,
            json={"decision": decision, "revision": row["revision"]},
        )

    assert choose(old, "apply").status_code == 409
    assert choose({**current, "id": ambiguous["id"]}, "keep").status_code == 409
    assert choose(ambiguous, "apply").status_code == 409
    keep = choose(ambiguous, "keep").json()
    assert choose(ambiguous, "keep").json() == keep and keep["decision"] == "keep"
    (retry,) = _send_timer(client, agenda, token, stop)
    assert retry["resolution"]["decision"] == "keep"
    assert (
        client.delete(
            f"/api/v1/me/plugin-api-tokens/{start['origin']['device_id']}", headers=headers
        ).status_code
        == 204
    )
    assert choose(current, "apply").status_code == 409
    assert client.get(web).json()["items"][0]["blocked"] == "authorization"
    assert client.get("/api/v1/time-records/running").json()[0]["id"] == start["record_id"]


def test_timer_decision_race_and_pages(
    timer_client: TestClient, agenda: Path, api_account: tuple[str, str]
) -> None:
    """相反选择并发提交只有一个结果，分页不漏，并且其他设备不能定点读取。"""
    from concurrent.futures import ThreadPoolExecutor

    client = timer_client
    headers, token = _authorize_timer(client, agenda, api_account)
    web = "/api/v1/time-records/conflicts"
    pause = _intent("pause", "pause", 1, 5)
    rows = _send_timer(
        client, agenda, token, pause, *[_intent(f"s{i}", "stop", 1, 6) for i in range(20)]
    )
    _send_timer(client, agenda, token, _intent("start", "start", 0, 2))
    view = client.get(web).json()
    assert len(view["items"]) == 20
    assert view["next_after"] == str(rows[19]["conflict_id"])
    tail = client.get(web, params={"after": view["next_after"]}).json()
    assert [r["id"] for r in tail["items"]] == [str(rows[-1]["conflict_id"])]
    row = view["items"][0]
    url = f"{web}/{row['id']}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(
                client.post,
                url,
                headers=headers,
                json={"decision": choice, "revision": row["revision"]},
            )
            for choice in ("apply", "keep")
        ]
        results = [f.result(timeout=20) for f in attempts]
    assert sorted(r.status_code for r in results) == [200, 409]
    decision = next(r.json()["decision"] for r in results if r.status_code == 200)
    assert _send_timer(client, agenda, token, pause)[0]["resolution"]["decision"] == decision
    assert len(client.get("/api/v1/time-records/running").json()) == int(decision == "keep")
    other = _issue_device(client, headers, agenda.name + ".timer.write")
    assert (
        client.get(
            f"/api/v1/plugins/{agenda.name}/write/conflicts",
            params={"conflict_id": row["id"]},
            headers=other,
        ).json()["items"]
        == []
    )


def test_timer_handoff(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """双端只能用原设备和原映射。交接与离线冲突不涉及其他计时。"""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime

    c = timer_client
    h, old = _authorize_timer(c, agenda, api_account)
    base = "/api/v1/time-records"
    web = base + "/linked-timer"
    plugin = "/api/v1/plugins/" + agenda.name
    read = plugin + "/write/timer_state"
    selector = {"remote": "demo-1", "link_id": "chain", "limit": 2}

    def device() -> dict[str, str]:
        result = c.post(
            "/api/v1/me/plugin-api-tokens",
            headers=h,
            json={
                "label": "private test label",
                "scopes": [agenda.name + ".timer.write", agenda.name + ".timer.state"],
            },
        )
        assert result.status_code == 201, result.text
        return {"Authorization": "Bearer " + result.json()["token"]}

    def enable(value: bool) -> None:
        c.patch(
            plugin + "/settings",
            headers=h,
            json={"items": [{"key": "sdk_timer_state", "value": value}]},
        ).raise_for_status()

    def action(name: str) -> dict[str, Any]:
        now = c.get(web).json()
        assert not now["blocked"], now
        return {
            "action": name,
            "op_id": uuid.uuid4().hex,
            "expected_version": now["version"],
            **{k: now[k] for k in ("plugin_id", "peer_id", "link_id", "holder", "resource_id")},
        }

    a, b = device(), device()
    native = c.post(base, headers=h, json={"description": "parallel"}).json()
    start = _intent("s", "start", 0, 1)
    (opened,) = _send_timer(c, agenda, a, start)
    assert opened["origin"]["device_id_text"] == str(opened["origin"]["device_id"])
    assert c.get(web).json()["blocked"] == "authorization"
    assert c.post(read, headers=a, json=selector).status_code == 403
    enable(True)
    for token in (old, _issue_device(c, h, agenda.name + ".timer.state")):
        assert c.post(read, headers=token, json=selector).status_code == 403
    assert c.post(read, headers=h, json=selector).status_code == 401
    assert c.post(read, headers=b, json=selector).status_code == 404
    assert c.post(read, headers=a, json={**selector, "remote": "wrong"}).status_code == 404
    assert c.post(read, headers=a, json={**selector, "after": "2"}).status_code == 409
    assert c.post(read, headers=a, json={**selector, "device_id": "1"}).status_code in (400, 422)
    take = action("take")
    assert c.get(web, headers=a).status_code == 401
    assert c.post(web, headers=a, json=take).status_code == 401
    assert c.post(web, headers=h, json={**take, "holder": "meridian"}).status_code == 409
    assert c.post(web, headers=h, json={**take, "resource_id": "99999"}).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        attempts = [
            pool.submit(c.post, web, headers=h, json={**take, "op_id": i}) for i in ["one", "two"]
        ]
        results = [f.result(timeout=12) for f in attempts]
    assert sorted(r.status_code for r in results) == [200, 409]
    committed = next(r.json() for r in results if r.status_code == 200)
    assert committed["holder"] == "meridian" and committed["version"] == "2"
    retry = {**take, "op_id": committed["op_id"]}
    assert c.post(web, headers=h, json=retry).json() == committed
    assert c.post(web, headers=h, json={**retry, "action": "pause"}).status_code == 409
    assert {r["id"] for r in c.get(base + "/running").json()} == {native["id"], opened["record_id"]}
    late = _intent("late", "pause", 1, 4)
    attack = _intent("wrong", "finish", 2, 5, at=datetime.now(UTC).isoformat())
    blocked = _send_timer(c, agenda, a, late, attack)
    assert [r["reason"] for r in blocked] == ["out_of_order", "link_mismatch"]
    assert _send_timer(c, agenda, a, late) == blocked[:1]
    assert len(c.get(base + "/conflicts").json()["items"]) == 2
    for choice, state in [("pause", "paused"), ("return", "paused")]:
        r = c.post(web, headers=h, json=action(choice))
        assert r.status_code == 200 and r.json()["state"] == state, r.text
    resume = _intent("resume", "resume", 4, 6, at=datetime.now(UTC).isoformat())
    (active,) = _send_timer(c, agenda, a, resume)
    assert active["version"] == 5 and active["record_id"] != opened["record_id"]
    assert _send_timer(c, agenda, a, resume)[0]["status"] == "duplicate"
    for choice in ("take", "pause", "resume", "finish"):
        r = c.post(web, headers=h, json=action(choice))
        assert r.status_code == 200, r.text
    assert c.get(web).json() is None
    assert c.get(base + "/running").json() == [native]
    changes = []
    after = "0"
    for _ in range(6):
        page = c.post(read, headers=a, json={**selector, "after": after})
        assert page.status_code == 200, page.text
        assert "private test label" not in page.text and "parallel" not in page.text
        data = page.json()
        assert data["current"]["state"] == "finished"
        changes.extend(data["items"])
        after = data["next_after"]
        if not data["has_more"]:
            break
    assert [x["version"] for x in changes] == list(map(str, range(1, 10)))
    assert changes[1]["origin"]["kind"] == "meridian" and changes[4]["origin"]["kind"] == "device"
    assert c.post(read, headers=a, json={**selector, "after": after}).json()["items"] == []
    other, _ = _authorize_timer(c, agenda, other_api_account)
    assert c.get(web).json() is None
    assert c.post(web, headers=other, json=retry).status_code == 403
    h = login(c, api_account)
    enable(False)
    assert c.post(read, headers=a, json=selector).status_code == 403
    enable(True)
    c.delete("/api/v1/me/plugin-api-tokens/" + take["peer_id"], headers=h).raise_for_status()
    assert c.post(read, headers=a, json=selector).status_code == 401
    assert c.post(web, headers=h, json=retry).status_code == 403


def test_timer_state_late_resolution(
    timer_client: TestClient, agenda: Path, api_account: tuple[str, str]
) -> None:
    """低编号的冲突被应用后仍能增量读到，原生操作导致漂移时拒绝交接。"""
    c = timer_client
    h, _ = _authorize_timer(c, agenda, api_account)
    base = "/api/v1/plugins/" + agenda.name
    c.patch(
        base + "/settings", headers=h, json={"items": [{"key": "sdk_timer_state", "value": True}]}
    ).raise_for_status()
    issued = c.post(
        "/api/v1/me/plugin-api-tokens",
        headers=h,
        json={
            "label": "peer",
            "scopes": [agenda.name + ".timer.write", agenda.name + ".timer.state"],
        },
    ).json()
    token = {"Authorization": "Bearer " + issued["token"]}
    selector = {"link_id": "chain", "remote": "demo-1"}
    time = "/api/v1/time-records"
    read = base + "/write/timer_state"
    web = time + "/linked-timer"
    pause = _intent("early", "pause", 1, 5)
    _send_timer(c, agenda, token, pause)
    (start,) = _send_timer(c, agenda, token, _intent("begin", "start", 0, 1))
    first = c.post(read, headers=token, json=selector).json()
    assert first["next_after"] == "1"
    assert first["segment"]["id"] == str(start["record_id"])
    conflict = c.get(time + "/conflicts").json()["items"][0]
    c.post(
        time + "/conflicts/" + conflict["id"],
        headers=h,
        json={"revision": conflict["revision"], "decision": "apply"},
    ).raise_for_status()
    changes = c.post(read, headers=token, json={**selector, "after": "1"}).json()
    assert [r["version"] for r in changes["items"]] == ["2"]
    assert changes["current"]["origin"] == {"kind": "device", "op_id": "early", "resolved": True}
    head = c.get(web).json()
    body = {
        **{k: head[k] for k in ("plugin_id", "peer_id", "holder", "resource_id", "link_id")},
        "op_id": "take",
        "action": "take",
        "expected_version": "2",
    }
    assert c.post(web, json=body).status_code == 403
    rid = start["record_id"]
    row = c.get(f"{time}/{rid}").json()
    c.patch(
        f"{time}/{rid}",
        headers=h,
        json={"description": "manual", "timer_version": row["timer_version"]},
    ).raise_for_status()
    assert c.get(web).json()["blocked"] == "native_changed"
    assert c.post(read, headers=token, json=selector).json()["blocked"] == "native_changed"
    assert c.post(web, headers=h, json=body).status_code == 409
    assert c.get(f"{time}/{rid}").json()["description"] == "manual"


def test_project_page(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """用随机插件名核对项目页的声明、隔离、叶子统计和跨日历分页。"""
    shutil.copytree(SDK / "examples/project_digest", agenda, dirs_exist_ok=True)
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    with pytest.raises(ValueError):
        read_declaration(agenda)
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    for bad in (
        original + '\nhref="https://invalid.example"',
        original.replace("sync = false", "sync = true"),
        original.replace("projects.detail.read", "projects.write"),
    ):
        manifest.write_text(bad)
        with pytest.raises(ValueError):
            read_declaration(agenda)
    manifest.write_text(original)
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    app = create_app(settings)
    assert agenda.name in app.state.plugins.ids(), app.state.plugins.unavailable
    with TestClient(app) as c:
        h = login(c, api_account)
        base = "/api/v1/"
        plugin = base + "plugins/" + agenda.name
        url = plugin + "/project-page"
        window = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-02T00:00:00Z"}

        def create(path: str, **fields: Any) -> int:
            r = c.post(base + path, headers=h, json=fields)
            assert r.status_code == 201, r.text
            return int(r.json()["id"])

        def grant(**values: Any) -> int:
            r = c.patch(
                plugin + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            )
            return r.status_code

        def read(**options: Any) -> dict[str, Any]:
            r = c.post(url, headers=h, json={**window, **options})
            assert r.status_code == 200, r.text
            assert "no-store" in r.headers["cache-control"] and "private-title" not in r.text
            return dict(r.json())

        c.patch(plugin + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
        assert c.post(url, headers=h, json=window).status_code == 403
        fields = c.get(plugin + "/settings").json()["items"]
        key = next(i["key"] for i in fields if i["key"].startswith("sdk_grant_"))
        first, second, hidden = [create("calendars", name=name) for name in ("A", "B", "C")]
        pid = create("tasks/projects", name="Alpha")
        other = create("tasks/projects", name="private-title")
        org = {"project_id": pid}
        root = create("tasks", calendar_id=first, summary="root", organization=org)
        rev = next(
            t["resource_revision"] for t in c.get(base + "tasks").json()["items"] if t["id"] == root
        )
        child = create(
            "tasks",
            calendar_id=second,
            summary="leaf",
            percent_complete=100,
            organization={**org, "parent_id": root, "parent_revision": rev},
        )
        create("tasks", calendar_id=first, summary="cancel", status="CANCELLED", organization=org)
        create(
            "tasks",
            calendar_id=first,
            summary="weekly",
            time_type="date",
            dtstart="2026-03-01",
            rrule="FREQ=WEEKLY;COUNT=3",
            organization=org,
        )
        private = create("tasks", calendar_id=hidden, summary="private-title", organization=org)
        create(
            "events",
            calendar_id=second,
            summary="meeting",
            project_id=pid,
            time_type="date",
            dtstart="2026-03-01",
        )
        for link in (child, private, None):
            create(
                "time-records",
                description="private-title" if link == private else "work",
                project_id=pid,
                linked_resource_id=link,
                started_at="2026-02-28T23:00:00Z",
                ended_at="2026-03-01T01:00:00Z",
            )
        create(
            "time-records",
            project_id=pid,
            started_at=window["end"],
            ended_at="2026-03-02T00:15:00Z",
        )
        assert (
            grant(
                **{key: True},
                sdk_page_projects=str(pid),
                sdk_page_calendars=[first],
                sdk_page_time=True,
                sdk_page_tasks=True,
                sdk_page_summary=True,
            )
            == 200
        )
        assert c.post(url, headers=h, json={**window, "limit": 51}).status_code in (400, 422)
        assert (
            c.post(url, headers=h, json={**window, "end": "2028-03-01T00:00:00Z"}).status_code
            == 400
        )
        metric = read()["projects"][0]
        assert metric == {
            "id": pid,
            "name": "Alpha",
            "completed": 0,
            "total": 1,
            "recurring": 1,
            "events": None,
            "seconds": 0,
        }
        assert c.post(url, headers=h, json={**window, "project_id": pid}).status_code == 403
        assert grant(sdk_page_detail=True, sdk_page_calendars=[first, second]) == 200
        assert (
            c.post(
                url, headers=h, json={**window, "project_id": pid, "section": "events"}
            ).status_code
            == 403
        )
        assert c.post(url, headers=h, json={**window, "project_id": other}).status_code == 403
        assert grant(sdk_page_events=True) == 200
        assert not read()["board"]
        assert (
            c.post(plugin + "/project-board", headers=h, json={"project_id": pid}).status_code
            == 403
        )
        metric = read()["projects"][0]
        assert (metric["completed"], metric["total"], metric["seconds"], metric["events"]) == (
            1,
            1,
            3600,
            1,
        )
        rows: list[str] = []
        after = "0"
        while after:
            page = read(project_id=pid, section="tasks", limit=1, after=after)
            rows.extend(e["title"] for e in page["entries"])
            after = page["next_after"]
        assert rows == ["root", "leaf", "weekly"]
        assert len(read(project_id=pid, section="time")["entries"]) == 1
        assert grant(sdk_page_independent=True) == 200
        assert read()["projects"][0]["seconds"] == 7200

        # 覆盖按集合和 UID 生效。即使缓存的资源号已丢失，也不能从父项或工时推断子项。
        async def hide_child() -> None:
            engine = create_engine(integration_settings)
            try:
                async with session_scope(create_session_factory(engine)) as session:
                    resource = await session.get(DavResource, child)
                    uid = await session.scalar(
                        select(User.id).where(User.username == api_account[0])
                    )
                    assert resource and uid
                    session.add(
                        CalendarOverlay(
                            user_id=uid,
                            collection_id=second,
                            uid=resource.uid,
                            kind="hide",
                            scope="all",
                            overlay_rev=1,
                        )
                    )
            finally:
                await engine.dispose()

        asyncio.run(hide_child())
        filtered = read(project_id=pid, section="tasks")
        assert [entry["title"] for entry in filtered["entries"]] == ["root", "weekly"]
        assert filtered["projects"][0]["completed"] == 0
        assert filtered["projects"][0]["total"] == 1
        assert filtered["projects"][0]["seconds"] == 3600
        assert grant(sdk_page_tasks=False) == 200
        assert read()["projects"][0]["seconds"] == 3600
        assert read(project_id=pid, section="events")["entries"][0]["title"] == "meeting"
        pat = _issue_device(c, h, "host:time.read")
        assert c.post(url, headers=pat, json=window).status_code == 401
        h = login(c, other_api_account)
        c.patch(plugin + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
        assert grant(sdk_page_projects=str(pid)) >= 400
        assert grant(sdk_page_calendars=[first]) >= 400
        assert c.post(url, headers=h, json=window).status_code == 403
        h = login(c, api_account)
        assert grant(**{key: False}) == 200
        assert c.post(url, headers=h, json=window).status_code == 403
        assert grant(**{key: True}) == 200
        c.patch(plugin + "/enabled", headers=h, json={"enabled": False}).raise_for_status()
        assert c.post(url, headers=h, json=window).status_code == 404
        assert c.get(base + f"tasks/{root}").json()["project_id"] == pid


def test_project_board(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """真实加载声明，验证状态转换只落在授权项目的单个当前版本。"""
    from concurrent.futures import ThreadPoolExecutor

    shutil.copytree(SDK / "examples/project_board", agenda, dirs_exist_ok=True)
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    for invalid in ('"projects.board.read", ', '"projects.detail.read", '):
        manifest.write_text(original.replace(invalid, ""))
        with pytest.raises(ValueError):
            read_declaration(agenda)
    manifest.write_text(original)
    app = create_app(
        integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    )
    assert agenda.name in app.state.plugins.ids(), app.state.plugins.unavailable
    with TestClient(app) as c:
        h = login(c, api_account)
        base = "/api/v1/"
        plugin = base + "plugins/" + agenda.name
        url = plugin + "/project-board"
        write = url + "/status"
        c.patch(plugin + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
        grant = next(
            i["key"]
            for i in c.get(plugin + "/settings").json()["items"]
            if i["key"].startswith("sdk_grant_")
        )

        def settings(**values: Any) -> None:
            c.patch(
                plugin + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            ).raise_for_status()

        def create(path: str, **fields: Any) -> int:
            r = c.post(base + path, headers=h, json=fields)
            assert r.status_code == 201, r.text
            return int(r.json()["id"])

        a, b, hidden = [create("calendars", name=name) for name in ("Team", "Personal", "Hidden")]
        pid = create("tasks/projects", name="P")
        another = create("tasks/projects", name="Q")
        org = {"project_id": pid}
        rid = create(
            "tasks",
            calendar_id=a,
            summary="Same",
            percent_complete=30,
            description="Preserve",
            categories=["keep"],
            organization=org,
        )
        path = base + f"tasks/{rid}"
        before = c.get(path).json()
        rev = next(
            r["resource_revision"] for r in c.get(base + "tasks").json()["items"] if r["id"] == rid
        )
        sibling = create("tasks", calendar_id=b, summary="Same", organization=org)
        child = create(
            "tasks",
            calendar_id=hidden,
            summary="Secret",
            organization={**org, "parent_id": rid, "parent_revision": rev},
        )
        child_path = base + f"tasks/{child}"
        untouched = c.get(child_path).json()
        series = create(
            "tasks",
            calendar_id=a,
            summary="Series",
            time_type="date",
            dtstart="2026-03-01",
            rrule="FREQ=WEEKLY;COUNT=3",
            organization=org,
        )
        create("tasks", calendar_id=a, summary="Cancelled", status="CANCELLED", organization=org)
        record = create(
            "time-records", project_id=pid, linked_resource_id=rid, description="Parallel"
        )
        work = base + f"time-records/{record}"
        timer = c.get(work).json()
        body = {"project_id": pid}
        assert c.post(url, headers=h, json=body).status_code == 403
        settings(
            **{grant: True},
            sdk_page_projects=f"{pid},{another}",
            sdk_page_calendars=[a, b],
            sdk_page_summary=True,
            sdk_page_tasks=True,
            sdk_page_detail=True,
        )

        def board(**opts: Any) -> dict[str, Any]:
            r = c.post(url, headers=h, json={**body, **opts})
            assert r.status_code == 200, r.text
            assert "Secret" not in r.text and "Hidden" not in r.text
            return {col["status"]: col for col in r.json()["columns"]}

        def command(target: str, task: int = rid) -> dict[str, Any]:
            card = next(
                card for col in board().values() for card in col["cards"] if card["id"] == str(task)
            )
            return {**body, "id": str(task), "target": target, "revision": card["revision"]}

        first = command("COMPLETED")
        assert c.post(write, headers=h, json=first).status_code == 403
        settings(sdk_board_write=True)
        assert c.post(write, headers=h, json=first).status_code == 403
        settings(sdk_board_calendars=[a])
        cols = board()
        assert cols["COMPLETED"]["total"] == 0
        assert cols["CANCELLED"]["cards"][0]["targets"] == []
        assert c.post(write, headers=h, json=command("COMPLETED", series)).status_code == 409
        assert c.post(write, headers=h, json=command("COMPLETED", sibling)).status_code == 403
        pat = _issue_device(c, h, "host:tasks.write")
        assert c.post(write, headers=pat, json=first).status_code == 401
        assert c.post(write, headers=h, json={**first, "target": "CANCELLED"}).status_code in (
            400,
            422,
        )
        assert c.post(write, headers=h, json={**first, "project_id": another}).status_code == 403
        assert c.post(write, headers=h, json=command("IN-PROCESS")).status_code == 204
        active = c.get(path).json()
        assert active["status"] == "IN-PROCESS" and active["percent_complete"] == 30
        assert c.post(write, headers=h, json=first).status_code == 409
        finish = command("COMPLETED")
        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(c.post, write, headers=h, json=finish) for _ in range(2)]
            assert sorted(r.result(timeout=12).status_code for r in results) == [204, 409]
        done = c.get(path).json()
        assert done["percent_complete"] == 100 and done["completed"]
        assert c.post(write, headers=h, json=command("IN-PROCESS")).status_code == 409
        assert c.post(write, headers=h, json=command("NEEDS-ACTION")).status_code == 204
        reopened = c.get(path).json()
        assert (
            reopened["status"] == "NEEDS-ACTION"
            and reopened["percent_complete"] == 0
            and not reopened["completed"]
        )
        for key in ("description", "categories", "uid", "href", "project_id"):
            assert reopened[key] == before[key]
        assert c.get(child_path).json() == untouched
        assert c.get(work).json() == timer
        assert c.get(base + f"tasks/{sibling}").json()["status"] is None
        move = command("COMPLETED")
        settings(sdk_board_write=False)
        assert c.post(write, headers=h, json=move).status_code == 403
        settings(sdk_board_write=True)
        c.patch(path, headers=h, json={"calendar_id": b}).raise_for_status()
        assert c.post(write, headers=h, json=move).status_code == 403
        settings(sdk_board_calendars=[a, b])
        assert c.post(write, headers=h, json=move).status_code == 409
        current = c.get(path).json()
        moved = command("COMPLETED")
        c.patch(
            path,
            headers=h,
            json={"project_revision": current["project_revision"], "project_id": another},
        ).raise_for_status()
        assert c.post(write, headers=h, json=moved).status_code == 403
        for i in range(12):
            create("tasks", calendar_id=a, summary=str(i), organization=org)
        one = board()["NEEDS-ACTION"]
        two = board(pages={"NEEDS-ACTION": 1})["NEEDS-ACTION"]
        assert one["total"] == two["total"] == 14
        assert len({t["id"] for t in one["cards"] + two["cards"]}) == 14
        settings(sdk_page_detail=False)
        assert c.post(url, headers=h, json=body).status_code == 403
        assert c.post(write, headers=h, json=moved).status_code == 403
        other = login(c, other_api_account)
        assert c.post(write, headers=other, json=move).status_code in (403, 404)


def test_project_timeline(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """项目时间线按用户时区划日，里程碑跨重启保留，撤权和旧版本拒写。"""
    from concurrent.futures import ThreadPoolExecutor

    shutil.copytree(SDK / "examples/project_timeline", agenda, dirs_exist_ok=True)
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    manifest = agenda / "meridian.toml"
    original_manifest = manifest.read_text()
    manifest.write_text(original_manifest.replace('"projects.timeline.read", ', ""))
    with pytest.raises(ValueError, match="能力依赖"):
        read_declaration(agenda)
    manifest.write_text(original_manifest)
    conf = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    base = "/api/v1/"
    plugin = base + "plugins/" + agenda.name
    url = plugin + "/project-timeline"
    write = url + "/milestone"
    with TestClient(create_app(conf)) as c:
        h = login(c, api_account)

        def enabled(on: bool) -> None:
            c.patch(plugin + "/enabled", headers=h, json={"enabled": on}).raise_for_status()

        enabled(True)
        grant = next(
            i["key"]
            for i in c.get(plugin + "/settings").json()["items"]
            if i["key"].startswith("sdk_grant_")
        )

        def settings(**values: Any) -> None:
            c.patch(
                plugin + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            ).raise_for_status()

        def create(path: str, **values: Any) -> int:
            r = c.post(base + path, headers=h, json=values)
            assert r.status_code == 201, r.text
            return int(r.json()["id"])

        a, b, hidden = [create("calendars", name=s) for s in ("A", "B", "secret")]
        pid = create("tasks/projects", name="Plan")
        second = create("tasks/projects", name="Other")
        day = "2026-03-02"
        body = {"project_id": pid, "first": day, "last": day, "view": "scheduled", "page": 0}

        def read(**options: Any) -> dict[str, Any]:
            r = c.post(url, headers=h, json={**body, **options})
            assert r.status_code == 200, r.text
            assert "secret" not in r.text and "no-store" in r.headers["cache-control"]
            return dict(r.json())

        def tasks(name: str, **fields: Any) -> int:
            return create(
                "tasks", calendar_id=a, summary=name, organization={"project_id": pid}, **fields
            )

        root = tasks("span", dtstart="2026-03-01", due=day, time_type="date")
        original = c.get(base + f"tasks/{root}").json()
        tasks("due", due=day, time_type="date")
        tasks("open", dtstart=day, time_type="date")
        tasks("none")
        tasks("weekly", dtstart=day, time_type="date", rrule="FREQ=WEEKLY;COUNT=5")
        for cal, name in ((hidden, "secret"), (b, "trip")):
            create(
                "events",
                calendar_id=cal,
                summary=name,
                project_id=pid,
                time_type="date",
                dtstart="2026-03-01",
                dtend="2026-03-03",
            )
        for name, start, end in (
            ("night", "2026-03-01T15:00:00", "2026-03-01T17:00:00"),
            ("before", "2026-03-01T14:00:00", "2026-03-01T16:00:00"),
            ("after", "2026-03-02T16:00:00", "2026-03-02T17:00:00"),
        ):
            create(
                "events",
                calendar_id=b,
                summary=name,
                project_id=pid,
                time_type="zoned",
                tzid="UTC",
                dtstart=start + "+00:00",
                dtend=end + "+00:00",
            )
        item = {
            "id": uuid.uuid4().hex,
            "title": "Alpha",
            "target": day,
            "done": False,
            "revision": 0,
            "project_id": pid,
        }

        def save(**values: Any) -> int:
            return c.post(write, headers=h, json={**item, **values}).status_code

        settings(
            **{grant: True},
            sdk_page_projects=str(pid),
            sdk_page_calendars=[a, b],
            sdk_page_tasks=True,
            sdk_page_events=True,
            sdk_page_detail=True,
            sdk_page_summary=True,
        )
        assert c.post(url, headers=h, json=body).status_code == 403
        settings(sdk_timeline_read=True)
        assert save() == 403
        data = read()
        assert not data["writable"]
        rows = {row["title"]: row for row in data["rows"]}
        assert set(rows) == {"span", "due", "open", "trip", "night"}
        assert rows["night"]["start"] == "2026-03-01" and rows["night"]["end"] == day
        assert rows["trip"]["end"] == day and rows["trip"]["start_at"] is None
        assert rows["due"]["start"] is None and rows["due"]["end"] == day
        assert rows["open"]["end"] is None and rows["span"]["end"] == day
        assert read(view="unscheduled")["rows"][0]["title"] == "none"
        series = read(view="series")["rows"][0]
        assert series["title"] == "weekly" and not series["start"]

        def zone(name: str) -> None:
            c.patch(base + "me", headers=h, json={"default_tzid": name}).raise_for_status()
            h.update(csrf_headers(c))

        zone("America/Los_Angeles")
        shifted = {row["title"]: row for row in read()["rows"]}
        assert shifted["due"]["end"] == shifted["span"]["end"] == day
        assert shifted["trip"]["end"] == day and "night" not in shifted
        tasks("dst", dtstart="2026-03-07", due="2026-03-10", time_type="date")
        zone("Asia/Shanghai")
        dst = read(first="2026-03-10", last="2026-03-10")["rows"]
        assert len(dst) == 1 and dst[0]["end"] == "2026-03-10"
        settings(sdk_page_events=False)
        assert read()["total"] == 3
        settings(sdk_page_tasks=False, sdk_page_events=True)
        assert read()["total"] == 2 and read(view="series")["total"] == 0
        settings(sdk_milestones_write=True, sdk_page_calendars=[a], sdk_page_tasks=True)
        assert read()["total"] == 3
        assert save(project_id=second) == 403
        assert save(title="  ") >= 400
        assert save(target="2026-02-30") >= 400
        assert save(target=0) >= 400
        assert save(task_id=root) >= 400
        assert save() == 204 and save() == 409
        assert (
            c.post(write, headers={**h, "Authorization": "Bearer denied"}, json=item).status_code
            == 401
        )
        assert save(revision=1, title="Beta", target="2026-03-03") == 204
        assert read()["total"] == 3
        assert save(revision=1) == 409
        with ThreadPoolExecutor(2) as pool:
            writes = [pool.submit(save, revision=2, done=True) for _ in range(2)]
            assert sorted(t.result(timeout=10) for t in writes) == [204, 409]
        assert read(view="milestones")["rows"][0]["done"]
        assert save(revision=3, done=False) == 204
        assert c.get(base + f"tasks/{root}").json() == original
        for index in range(25):
            assert save(id=uuid.uuid4().hex, title=str(index), target="2026-04-01") == 204
        first = read(view="milestones")
        last = read(view="milestones", page=1)
        assert first["total"] == last["total"] == 26
        assert len({r["id"] for r in first["rows"] + last["rows"]}) == 26
        settings(sdk_page_projects=str(second))
        assert read(project_id=second, view="milestones")["total"] == 0
        assert save(revision=4) == 403
        settings(sdk_page_projects=str(pid), sdk_milestones_write=False)
        assert save(revision=4) == 403
        settings(sdk_milestones_write=True, sdk_timeline_read=False)
        assert save(revision=4) == 403
        settings(sdk_timeline_read=True)
        enabled(False)
        assert c.post(url, headers=h, json=body).status_code == 404
    clear_plugin_enabled_cache()
    reset_loaded_plugins()
    with TestClient(create_app(conf)) as c:
        h = login(c, api_account)
        enabled(True)
        saved = read(view="milestones")["rows"][0]
        assert saved["id"] == item["id"] and saved["revision"] == 4 and not saved["done"]
        h = login(c, other_api_account)
        assert c.post(url, headers=h, json=body).status_code in (403, 404)
        assert save(revision=4) in (403, 404)


def test_device_identity(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """只确认当前设备授权。真实插件与 PG 上核对范围、轮换、失效及无持久写入。"""
    from sqlalchemy import event

    c = timer_client
    plugin = agenda.name
    base = "/api/v1/plugins/" + plugin
    path = base + "/device/identity"
    tokens = "/api/v1/me/plugin-api-tokens"
    write = plugin + ".timer.write"
    state = plugin + ".timer.state"
    h, old = _authorize_timer(c, agenda, api_account)
    uid = str(c.get("/api/v1/auth/me").json()["user"]["id"])
    grant = next(
        f["key"]
        for f in c.get(base + "/settings").json()["items"]
        if f["key"].startswith("sdk_grant_")
    )

    def issue(*scopes: str) -> dict[str, Any]:
        r = c.post(
            tokens, headers=h, json={"label": "not-public", "scopes": scopes, "expires_at": None}
        )
        assert r.status_code == 201
        return dict(r.json())

    def settings(key: str, on: bool) -> None:
        c.patch(
            base + "/settings", headers=h, json={"items": [{"key": key, "value": on}]}
        ).raise_for_status()

    def auth(item: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": "Bearer " + item["token"]}

    def check(headers: dict[str, str], expected: int = 200, url: str = path) -> dict[str, Any]:
        # 仅计数，不保留 SQL、参数或原始响应，避免失败时输出凭据。
        writes = []

        def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if statement.strip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
                writes.append(True)

        application: Any = c.app
        engine = application.state.engine.sync_engine
        event.listen(engine, "before_cursor_execute", observe)
        try:
            result = c.get(url, headers=headers, follow_redirects=False)
        finally:
            event.remove(engine, "before_cursor_execute", observe)
        assert not writes
        assert result.status_code == expected
        assert "no-store" in result.headers["cache-control"]
        assert "location" not in result.headers and "set-cookie" not in result.headers
        if "mra_" in result.text or "not-public" in result.text:
            pytest.fail("设备响应泄露凭据或标签", pytrace=False)
        return dict(result.json())

    item = issue(write, state, "host:tasks.read", plugin + ".status")
    readonly = issue(plugin + ".status")
    only_state = issue(state)
    host = issue("host:tasks.write")
    check({}, 401)
    check(auth(item), 401)
    web = c.cookies
    c.cookies = {}
    check({}, 401)
    check({"Authorization": "Bearer invalid"}, 401)
    check(auth(readonly), 403)
    check(auth(only_state), 403)
    check(auth(host), 403)
    check(auth(item), 403, "/api/v1/plugins/another/device/identity")
    check(auth(item), 401, path + "?user_id=9")
    check(auth(item), 404, path + "/")
    current = check(auth(item))
    assert current == {
        "user_id": uid,
        "device_id": str(item["id"]),
        "plugin_id": plugin,
        "scopes": sorted([write, plugin + ".status"]),
        "expires_at": None,
        "issuance": "issued",
        "key_version": 1,
    }
    assert check(auth(item)) == current
    assert check(old)["device_id"] != current["device_id"]
    c.cookies = web
    settings("sdk_timer_state", True)
    rotated = c.post(f"{tokens}/{item['id']}/rotate", headers=h)
    assert rotated.status_code == 201
    new = auth(rotated.json())
    c.cookies = {}
    check(auth(item), 401)
    updated = check(new)
    assert updated["user_id"] == uid and updated["issuance"] == "rotated"
    assert updated["device_id"] == current["device_id"] and updated["key_version"] == 2
    assert updated["scopes"] == sorted([state, write, plugin + ".status"])
    assert check(old)["scopes"] == [write]
    c.cookies = web
    for key in ("sdk_timer_write", grant):
        settings(key, False)
        c.cookies = {}
        check(new, 403)
        c.cookies = web
        settings(key, True)
    c.patch(base + "/enabled", headers=h, json={"enabled": False}).raise_for_status()
    c.cookies = {}
    check(new, 404)
    c.cookies = web
    c.patch(base + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
    c.delete(
        tokens + "/" + updated["device_id"], headers={**h, "If-Match": '"2"'}
    ).raise_for_status()
    c.cookies = {}
    check(new, 401)
    _, other = _authorize_timer(c, agenda, other_api_account)
    c.cookies = {}
    assert check(other)["user_id"] != uid
    assert check(old)["user_id"] == uid


def test_device_tasks(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """真实旧导入映射与独立待办 PAT 双向交换。"""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import event

    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    manifest = agenda / "meridian.toml"
    manifest.write_text(
        "task_sync=true\ntimer_write=true\n" + manifest.read_text().replace("2.0.0", "2.1.0")
    )
    with (agenda / "plugin.py").open("a") as entry:
        entry.write("""
def timer_batch(ctx,payload):
    return {"items":payload["operations"]}
""")
    app = create_app(
        integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    )
    p = agenda.name
    base = "/api/v1/plugins/" + p
    tasks = "/api/v1/tasks"
    with TestClient(app) as c:
        h, timer = _authorize_timer(c, agenda, api_account)

        def settings(**values: Any) -> None:
            c.patch(
                base + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            ).raise_for_status()

        def issue(*keys: str) -> dict[str, str]:
            response = c.post(
                "/api/v1/me/plugin-api-tokens",
                headers=h,
                json={
                    "label": "synthetic",
                    "scopes": [p + "." + k for k in keys],
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=4)).isoformat(),
                },
            )
            assert response.status_code == 201
            return {"Authorization": "Bearer " + response.json()["token"]}

        def native(title: str, **fields: Any) -> int:
            r = c.post(tasks, headers=h, json={"summary": title, "calendar_id": cal, **fields})
            assert r.status_code == 201
            return int(r.json()["id"])

        old = c.get(tasks).json()["items"][0]
        cal = old["collection_id"]
        pid = c.post(tasks + "/projects", headers=h, json={"name": "secret"}).json()["id"]
        private = c.post("/api/v1/calendars", headers=h, json={"name": "hidden"}).json()["id"]
        native("secret", calendar_id=private)
        native("secret", organization={"project_id": pid})
        native("secret", dtstart="2026-03-04", time_type="date", rrule="FREQ=DAILY;COUNT=2")
        local = native(
            "Same", description="native", categories=["keep"], time_type="date", due="2026-03-04"
        )
        write = issue("tasks.read", "tasks.write")
        read = issue("tasks.read")
        invalid = issue("tasks.write")
        web = c.cookies
        c.cookies = {}
        identity = base + "/device/identity"
        assert c.get(identity, headers=write).status_code == 403
        c.cookies = web
        settings(sdk_tasks_read=True, sdk_tasks_write=True, sdk_timer_write=False)
        c.cookies = {}
        assert c.get(identity, headers=timer).status_code == 403
        assert c.get(identity, headers=invalid).status_code == 403
        self = c.get(identity, headers=write).json()
        assert self["scopes"] == [p + ".tasks.read", p + ".tasks.write"]
        scope = self["task_scope"]

        def send(
            path: str,
            fields: dict[str, Any],
            status: int = 200,
            headers: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            res = c.post(
                base + "/tasks/" + path, headers=headers or write, json={"scope": scope, **fields}
            )
            assert res.status_code == status
            assert "secret" not in res.text
            return dict(res.json())

        values = {"title": "Same", "description": "incoming", "done": False}
        create = {"action": "create", "remote": "new", "values": values}
        writes = []

        def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if statement.strip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
                writes.append(True)

        event.listen(app.state.engine.sync_engine, "before_cursor_execute", observe)
        try:
            page = send("changes", {"limit": 1})
            plan = send("preview", create)
            imported = send("preview", {**create, "remote": "demo-1"})
        finally:
            event.remove(app.state.engine.sync_engine, "before_cursor_execute", observe)
        assert not writes and page["preview"] and page["has_more"]
        assert imported["plan"] == "mapped" and imported["base"]["id"] == str(old["id"])
        send("changes", {}, 403, read)
        send("changes", {}, 403, timer)
        cmd = {**create, "op_id": "a", "confirmation": plan["confirmation"]}
        send("apply", {**cmd, "confirmation": None}, 409)
        send("apply", cmd, 403, read)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(send, "apply", cmd) for _ in range(2)]
            acks = [f.result(timeout=15) for f in futures]
        assert sorted(a["duplicate"] for a in acks) == [False, True]
        rid = acks[0]["id"]
        assert rid != str(local) and acks[1]["id"] == rid
        send("apply", {**cmd, "remote": "other"}, 409)
        cursor = page["next_cursor"]
        lost = send("changes", {"cursor": cursor, "limit": 1})
        assert send("changes", {"cursor": cursor, "limit": 1}) == lost
        send("changes", {"cursor": "0" * 64}, 409)
        other_scope = c.get(identity, headers=read).json()["task_scope"]
        assert other_scope != scope
        send("changes", {"scope": other_scope}, headers=read)
        send("apply", {**cmd, "scope": other_scope}, 403, read)

        def scan() -> list[dict[str, Any]]:
            nonlocal cursor
            result = []
            for _ in range(10):
                part = send("changes", {"cursor": cursor, "limit": 1})
                result.extend(part["items"])
                cursor = part["next_cursor"]
                if not part["has_more"]:
                    return result
            raise AssertionError("游标没有前进")

        found = {row["base"]["id"]: row for row in scan()}
        assert set(found) == {str(old["id"]), str(local), rid}
        assert found[rid]["origin_op_id"] == "a" and found[str(old["id"])]["needs_lookup"]
        assert not scan()
        c.cookies = web
        rotated = c.post("/api/v1/me/plugin-api-tokens/" + self["device_id"] + "/rotate", headers=h)
        assert rotated.status_code == 201
        c.cookies = {}
        send("apply", cmd, 401)
        write = {"Authorization": "Bearer " + rotated.json()["token"]}
        assert c.get(identity, headers=write).json()["task_scope"] == scope
        assert send("apply", cmd)["duplicate"] and not scan()
        legacy = {"action": "bind", "remote": "demo-1", "base": imported["base"]}
        send("apply", {**legacy, "action": "edit", "op_id": "legacy-edit", "values": values}, 409)
        linked = send(
            "apply",
            {**legacy, "op_id": "legacy", "confirmation": send("preview", legacy)["confirmation"]},
        )
        assert linked["id"] == str(old["id"])
        assert scan()[0]["remote"] == "demo-1"
        # 模拟修复前已运行的链，只有双向来源保留了已确认的最新内容版本。
        c.cookies = web
        settings(sdk_timer_write=True)
        c.cookies = {}
        assert (
            _send_timer(c, agenda, timer, _intent("joint-start", "start", 0, 1))[0]["status"]
            == "committed"
        )

        async def before_upgrade() -> None:
            engine = create_engine(integration_settings)
            try:
                async with session_scope(create_session_factory(engine)) as session:
                    await session.execute(
                        delete(UserPluginStorage).where(
                            UserPluginStorage.plugin_id == p,
                            UserPluginStorage.key.startswith("timer.v1.source."),
                        )
                    )
            finally:
                await engine.dispose()

        asyncio.run(before_upgrade())
        note = {
            **legacy,
            "action": "edit",
            "op_id": "note",
            "values": {**imported["base"]["values"], "description": "new note"},
        }
        assert send("apply", note)["status"] == "committed"
        latest_note = scan()[0]["base"]
        assert latest_note["values"]["description"] == "new note"
        # 无链快照且两条内容基线都过期时，不能仅凭行号认领。
        c.cookies = web
        c.patch(
            tasks + "/" + str(old["id"]), headers=h, json={"description": "web note"}
        ).raise_for_status()
        c.cookies = {}
        blocked = _intent("unverified", "pause", 1, 2)
        assert _send_timer(c, agenda, timer, blocked)[0]["reason"] == "mapping_unavailable"
        fresh = scan()[0]["base"]
        assert fresh["values"]["description"] == "web note"
        assert (
            send(
                "apply",
                {
                    **note,
                    "op_id": "note2",
                    "base": fresh,
                    "values": {**fresh["values"], "description": "confirmed"},
                },
            )["status"]
            == "committed"
        )
        assert scan()[0]["base"]["values"]["description"] == "confirmed"
        paused = _intent("joint-pause", "pause", 1, 2)
        assert _send_timer(c, agenda, timer, paused)[0]["status"] == "committed"
        assert _send_timer(c, agenda, timer, paused)[0]["status"] == "duplicate"
        resumed, finished = _send_timer(
            c,
            agenda,
            timer,
            _intent("joint-resume", "resume", 2, 3),
            _intent("joint-finish", "finish", 3, 4),
        )
        assert (resumed["version"], finished["version"]) == (3, 4)
        bind = {"action": "bind", "remote": "native", "base": found[str(local)]["base"]}
        send("apply", {**bind, "op_id": "b", "confirmation": send("preview", bind)["confirmation"]})
        assert scan()[0]["remote"] == "native"
        c.cookies = web
        path = tasks + "/" + str(local)
        c.patch(path, headers=h, json={"description": "new local"}).raise_for_status()
        c.cookies = {}
        edit = {
            **bind,
            "action": "edit",
            "op_id": "c",
            "values": {**bind["base"]["values"], "title": "renamed", "done": True},
        }
        assert send("apply", edit)["status"] == "committed"
        updated = scan()[0]["base"]
        assert updated["values"] == {"title": "renamed", "description": "new local", "done": True}
        c.cookies = web
        current = c.get(path).json()
        assert current["categories"] == ["keep"] and current["due"] and current["completed"]
        c.patch(path, headers=h, json={"summary": "local edit"}).raise_for_status()
        c.cookies = {}
        clash = {
            **edit,
            "base": updated,
            "op_id": "d",
            "values": {**updated["values"], "title": "device edit"},
        }
        assert send("apply", clash)["reason"] == "concurrent"
        other = {
            **edit,
            "remote": "new",
            "base": found[rid]["base"],
            "op_id": "e",
            "values": {**values, "done": True},
        }
        assert send("apply", other)["status"] == "committed"
        assert c.get(base + "/tasks/conflicts", headers=write).status_code == 401
        c.cookies = web
        conflict = c.get(base + "/tasks/conflicts").json()["items"][0]
        assert conflict["current"]["title"] == "local edit"
        decision = {
            "conflict_id": conflict["conflict_id"],
            "expected": conflict["expected"],
            "choice": "apply",
        }
        c.patch(path, headers=h, json={"summary": "newer local edit"}).raise_for_status()
        assert c.post(base + "/tasks/resolve", headers=h, json=decision).status_code == 409
        decision["expected"] = c.get(base + "/tasks/conflicts").json()["items"][0]["expected"]
        assert c.post(base + "/tasks/resolve", headers=h, json=decision).status_code == 204
        assert c.post(base + "/tasks/resolve", headers=h, json=decision).status_code == 409
        assert c.get(path).json()["summary"] == "device edit"
        c.cookies = {}
        assert send("apply", clash)["resolution"] == "apply"
        latest = send("preview", {**create, "remote": "native"})["base"]
        assert (
            send(
                "apply",
                {
                    **edit,
                    "op_id": "f",
                    "base": latest,
                    "values": {**latest["values"], "done": False},
                },
            )["status"]
            == "committed"
        )
        c.cookies = web
        assert not c.get(path).json()["completed"]
        c.cookies = {}
        deletion = {**bind, "action": "delete", "op_id": "delete"}
        assert send("apply", deletion)["reason"] == "delete"
        c.cookies = web
        pending = c.get(base + "/tasks/conflicts").json()["items"][0]
        assert not pending["can_apply"]
        keep = {
            "conflict_id": pending["conflict_id"],
            "expected": pending["expected"],
            "choice": "keep",
        }
        assert c.post(base + "/tasks/resolve", headers=h, json=keep).status_code == 204
        assert c.get(path).status_code == 200
        c.cookies = {}
        assert send("apply", deletion)["resolution"] == "keep"
        c.cookies = web
        c.delete(path, headers=h).raise_for_status()
        c.cookies = {}
        assert send("apply", {**clash, "op_id": "g"})["reason"] == "unavailable"
        assert "id" not in send("apply", edit)
        c.cookies = web
        settings(sdk_tasks_write=False)
        c.cookies = {}
        send("apply", cmd, 403)
        assert c.get(identity, headers=write).json()["scopes"] == [p + ".tasks.read"]
        c.cookies = web
        settings(sdk_tasks_write=True, sdk_calendar=private)
        c.cookies = {}
        send("changes", {}, 403)
        send("apply", cmd, 403)
        login(c, other_api_account)
        assert c.get(base + "/tasks/conflicts").json()["items"] == []
        h, _ = _authorize_timer(c, agenda, other_api_account)
        settings(sdk_tasks_read=True, sdk_tasks_write=True)
        second = issue("tasks.read", "tasks.write")
        c.cookies = {}
        assert c.get(identity, headers=second).json()["user_id"] != self["user_id"]
        send("changes", {}, 403, second)
        send("apply", cmd, 403, second)


@pytest.mark.parametrize("change", ["generation", "old_generation", "uid", "mapping"])
def test_timer_pins_task_identity(
    timer_client: TestClient,
    agenda: Path,
    api_account: tuple[str, str],
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
    change: str,
) -> None:
    """内容修改可继续；同路径重建、原位替换 UID 或切换目标均不能继承旧链。"""
    from meridian.domain.resources.service import ResourceService

    c = timer_client
    h, token = _authorize_timer(c, agenda, api_account)
    (start,) = _send_timer(c, agenda, token, _intent("open", "start", 0, 1))
    task = c.get("/api/v1/tasks").json()["items"][0]
    c.patch(
        "/api/v1/tasks/" + str(task["id"]), headers=h, json={"summary": "ordinary edit"}
    ).raise_for_status()
    (pause,) = _send_timer(c, agenda, token, _intent("pause", "pause", 1, 2))
    assert pause["version"] == 2

    async def substitute() -> None:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as db:
                service = ResourceService(runtime_settings)
                mapping = (
                    await db.scalars(
                        select(UserPluginStorage).where(
                            UserPluginStorage.plugin_id == agenda.name,
                            UserPluginStorage.key.startswith("mapping."),
                        )
                    )
                ).one()
                r = await db.get(DavResource, int(task["id"]))
                assert r and r.uid and isinstance(mapping.value, dict)
                data = r.raw_data
                original = r.generation
                href = r.href
                if change == "old_generation":
                    await db.execute(
                        delete(UserPluginStorage).where(
                            UserPluginStorage.plugin_id == agenda.name,
                            UserPluginStorage.key.startswith("timer.v1.source."),
                        )
                    )
                if change.endswith("generation"):
                    await service.delete(db, resource_id=r.id)
                else:
                    data = data.replace(r.uid, "substitute-task")
                    if change == "mapping":
                        href = "other.ics"
                result = await service.put(
                    db, collection_id=r.collection_id, href=href, raw_data=data
                )
                current = await db.get(DavResource, result.resource_id, populate_existing=True)
                assert current and current.uid
                assert (current.id != int(task["id"])) == (change == "mapping")
                assert (current.generation != original) == change.endswith("generation")
                # 即使当前映射和新内容 ETag 一致，也不能覆盖计时开始时的身份。
                mapping.value = {
                    "id": current.id,
                    "etag": current.etag,
                    "generation": current.generation,
                }
        finally:
            await engine.dispose()

    asyncio.run(substitute())
    (rejected,) = _send_timer(c, agenda, token, _intent("late", "resume", 2, 3))
    assert rejected["reason"] == "mapping_unavailable"
    assert c.get(f"/api/v1/time-records/{start['record_id']}").json()["paused"]


def _install_catalog_example(agenda: Path) -> None:
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    for f in ("plugin.py", "meridian.toml"):
        shutil.copyfile(SDK / "examples/task_catalog" / f, agenda / f)


def test_device_catalog(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    runtime_settings: RuntimeSettings,
) -> None:
    """加载示例，逐条交换。验证不可见内容保留、个人授权、CAS、游标和回执。"""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import event

    from meridian.domain.resources.service import ResourceService
    from meridian.plugins.declarations import CATALOG_PERMISSIONS

    _install_catalog_example(agenda)
    app = create_app(
        integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    )
    p = agenda.name
    root = "/api/v1/plugins/" + p
    tasks = "/api/v1/tasks"
    identity = root + "/device/identity"
    with TestClient(app) as c:
        h = login(c, api_account)

        def setup() -> int:
            c.patch(root + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
            grant = next(
                i["key"]
                for i in c.get(root + "/settings").json()["items"]
                if i["key"].startswith("sdk_grant_")
            )
            cal = int(c.post("/api/v1/calendars", headers=h, json={"name": "Sync"}).json()["id"])
            settings(**{grant: True, "sdk_calendar": cal})
            return cal

        def settings(**values: Any) -> None:
            c.patch(
                root + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            ).raise_for_status()

        def issue(*keys: str) -> dict[str, str]:
            res = c.post(
                "/api/v1/me/plugin-api-tokens",
                headers=h,
                json={
                    "label": "synthetic",
                    "scopes": [p + "." + k for k in keys],
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
                },
            )
            assert res.status_code == 201
            return {"Authorization": "Bearer " + res.json()["token"]}

        def native(title: str, **fields: Any) -> str:
            return str(
                c.post(
                    tasks, headers=h, json={"summary": title, "calendar_id": cal, **fields}
                ).json()["id"]
            )

        cal = setup()
        keys = ["tasks.read", "tasks.write", *CATALOG_PERMISSIONS]
        device = issue(*keys)
        readonly = issue("catalog.projects.read", "catalog.projects.write", "catalog.tags.read")
        other = issue(*keys)
        legacy = issue("tasks.read", "tasks.write")
        web = c.cookies
        c.cookies = {}
        assert c.get(identity, headers=device).status_code == 403
        c.cookies = web
        projects = [
            str(c.post(tasks + "/projects", headers=h, json={"name": n}).json()["id"])
            for n in ("first", "second", "hidden-project")
        ]
        private = c.post("/api/v1/calendars", headers=h, json={"name": "private"}).json()["id"]
        native("hidden-calendar", calendar_id=private)
        native("hidden-project-task", organization={"project_id": projects[-1]})
        native(
            "hidden-recurring", dtstart="2026-03-04", time_type="date", rrule="FREQ=DAILY;COUNT=2"
        )
        rid = native("Work", categories=["keep", "hidden-tag"])
        native("Another", categories=["extra"])

        async def dav(insert_unknown: bool = False) -> str:
            engine = create_engine(integration_settings)
            try:
                async with session_scope(create_session_factory(engine)) as db:
                    r = await db.get(DavResource, int(rid))
                    assert r
                    if insert_unknown:
                        raw = r.raw_data.replace(
                            "END:VTODO", "X-KEEP;VALUE=TEXT:Mixed Case\\,未知\r\nEND:VTODO"
                        )
                        await ResourceService(runtime_settings).put(
                            db, collection_id=cal, href=r.href, raw_data=raw
                        )
                    return r.raw_data
            finally:
                await engine.dispose()

        original = asyncio.run(dav(True))
        assert "X-KEEP" in original

        def options() -> dict[str, str]:
            fields = c.get(root + "/catalog/options").json()
            return {i["name"]: i["id"] for items in fields.values() for i in items}

        ids = options()
        flags = {"sdk_" + k.replace(".", "_"): True for k in keys}
        settings(
            **flags, sdk_catalog_projects=",".join(projects[:2]), sdk_catalog_tags=ids["extra"]
        )
        c.cookies = {}
        me = c.get(identity, headers=device).json()
        scope = me["catalog_scope"]
        assert len(me["scopes"]) == len(keys)
        assert not c.get(identity, headers=legacy).json().get("catalog_scope")
        assert c.get(root + "/catalog/options", headers=device).status_code in (401, 403)

        def call(
            path: str, body: dict[str, Any], status: int = 200, auth: dict[str, str] | None = None
        ) -> dict[str, Any]:
            res = c.post(root + "/" + path, json=body, headers=auth or device)
            assert res.status_code == status
            assert "hidden-" not in res.text and "X-KEEP" not in res.text
            return dict(res.json())

        def plan(cmd: dict[str, Any], op: str) -> dict[str, Any]:
            preview = call("catalog/preview", cmd)
            assert preview["plan"] == cmd["action"]
            return {**cmd, "op_id": op, "confirmation": preview["confirmation"]}

        def review_row(op: str) -> dict[str, Any]:
            return next(
                x for x in c.get(root + "/tasks/conflicts").json()["items"] if x["op_id"] == op
            )

        def decide(item: dict[str, Any], choice: str = "apply") -> int:
            return c.post(
                root + "/tasks/resolve",
                headers=h,
                json={
                    "conflict_id": item["conflict_id"],
                    "expected": item["expected"],
                    "choice": choice,
                },
            ).status_code

        def apply(cmd: dict[str, Any]) -> dict[str, Any]:
            ack = call("catalog/apply", cmd)
            if ack["status"] == "pending":
                c.cookies = web
                row = review_row(cmd["op_id"])
                assert row["can_apply"] and row["proposed"] == cmd["name"]
                assert decide(row) == 204
                assert decide(row) == 409
                c.cookies = {}
                ack = call("catalog/apply", cmd)
                assert ack["resolution"] == "apply"
            assert ack["status"] == "committed"
            return ack

        pro = {"scope": scope, "kind": "projects"}
        tag = {"scope": scope, "kind": "tags"}
        expanded = {"scope": me["task_scope"], "catalog_scope": scope}
        writes = []

        def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if statement.strip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
                writes.append(True)

        event.listen(app.state.engine.sync_engine, "before_cursor_execute", observe)
        try:
            first = call("catalog/changes", {**pro, "limit": 1})
            target = first["items"][0]["base"]
            bind = plan({**pro, "base": target, "action": "bind", "remote": "001"}, "bind")
            create = plan({**tag, "action": "create", "remote": "t", "name": "New"}, "new")
        finally:
            event.remove(app.state.engine.sync_engine, "before_cursor_execute", observe)
        assert not writes and first["has_more"]
        call("catalog/apply", {**bind, "confirmation": "0" * 64}, 409)
        call("catalog/apply", bind, 403, other)
        call("catalog/changes", pro, 403, legacy)
        read_scope = c.get(identity, headers=readonly).json()["catalog_scope"]
        call(
            "catalog/preview",
            {**tag, "scope": read_scope, "action": "create", "name": "test", "remote": "t"},
            403,
            readonly,
        )
        call(
            "catalog/changes",
            {**pro, "scope": read_scope, "cursor": first["next_cursor"]},
            409,
            readonly,
        )
        page = {**pro, "limit": 1, "cursor": first["next_cursor"]}
        one = call("catalog/changes", page)
        assert one == call("catalog/changes", page)
        two = call("catalog/changes", {**page, "cursor": one["next_cursor"]})
        assert not two["has_more"] and two["items"][0]["base"]["id"] == projects[1]
        assert not call("catalog/changes", {**pro, "cursor": two["next_cursor"]})["items"]
        apply(bind)
        assert apply(bind)["duplicate"]
        assert call("catalog/apply", create)["status"] == "pending"
        c.cookies = web
        settings(sdk_catalog_tags_write=False)
        limited = review_row("new")
        assert not limited["can_apply"] and "proposed" not in limited
        settings(sdk_catalog_tags_write=True)
        assert decide(limited) == 409
        assert "New" not in options()
        c.cookies = {}
        apply(create)
        assert len(call("catalog/changes", tag)["items"]) == 1
        apply(plan({**pro, "action": "create", "name": "root", "remote": "002"}, "root"))
        assert len(call("catalog/changes", pro)["items"]) == 2
        c.cookies = web
        ids = options()
        settings(sdk_catalog_tags=ids["extra"] + "," + ids["New"])
        c.cookies = {}
        new = next(i for i in call("catalog/changes", tag)["items"] if i["remote"] == "t")
        apply(
            plan(
                {**tag, "action": "rename", "base": new["base"], "remote": "t", "name": "renamed"},
                "ren",
            )
        )
        renames = [
            plan({**pro, "base": target, "remote": "001", "action": "rename", "name": v}, v)
            for v in ("a", "b")
        ]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda x: call("catalog/apply", x), renames, timeout=15))
        assert all(r["status"] == "pending" for r in results)
        c.cookies = web
        requests = [review_row(v["op_id"]) for v in renames]
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(decide, requests, timeout=15))
        assert sorted(codes) == [204, 409]
        stale = renames[codes.index(409)]
        c.cookies = {}
        assert call("catalog/apply", stale)["duplicate"]
        call("catalog/apply", {**stale, "name": "other"}, 409)
        assert c.get(root + "/tasks/conflicts", headers=device).status_code in (401, 403)
        c.cookies = web
        item = c.get(root + "/tasks/conflicts").json()["items"][0]
        assert not item["can_apply"] and not item["current"]
        decision = {"expected": item["expected"], "conflict_id": item["conflict_id"]}
        assert (
            c.post(
                root + "/tasks/resolve", headers=h, json={**decision, "choice": "apply"}
            ).status_code
            == 409
        )
        c.post(
            root + "/tasks/resolve", headers=h, json={**decision, "choice": "keep"}
        ).raise_for_status()
        c.cookies = {}
        assert call("catalog/apply", stale)["resolution"] == "keep"

        def work() -> dict[str, Any]:
            return next(
                i for i in call("tasks/changes", expanded)["items"] if i["base"]["id"] == rid
            )

        row = work()
        assert row["links"]["tag_ids"] == []
        intent = {**expanded, "action": "bind", "base": row["base"], "remote": "job"}
        intent.update(op_id="task", confirmation=call("tasks/preview", intent)["confirmation"])
        call("tasks/apply", intent)

        def ref() -> dict[str, Any]:
            return {"remote": "job", "id": rid, "version": work()["links"]["version"]}

        current = call("catalog/changes", pro)["items"][0]["base"]
        assign = plan({**pro, "action": "assign", "task": ref(), "base": current}, "assign")
        tag_base = next(
            i["base"] for i in call("catalog/changes", tag)["items"] if i["remote"] == "t"
        )
        before = plan({**tag, "action": "assign", "task": ref(), "base": tag_base}, "before")
        apply(assign)
        assert work()["links"]["project_id"] == target["id"]
        assert asyncio.run(dav()) == original
        assert all(
            r["base"]["id"] != rid
            for r in call("tasks/changes", {"scope": me["task_scope"]})["items"]
        )
        assert call("catalog/apply", before)["status"] == "conflict"
        add = plan({**tag, "action": "assign", "task": ref(), "base": tag_base}, "add")
        c.cookies = web
        settings(sdk_catalog_tags_assign=False)
        c.cookies = {}
        call("catalog/apply", add, 403)
        assert asyncio.run(dav()) == original
        c.cookies = web
        settings(sdk_catalog_tags_assign=True)
        c.cookies = {}
        apply(add)
        assert apply(add)["duplicate"]
        assert work()["links"]["tag_ids"] == [ids["New"]]
        assert asyncio.run(dav()) == original.replace("keep,hidden-tag", "keep,hidden-tag,renamed")
        assert (
            call(
                "catalog/preview",
                {**tag, "action": "rename", "base": tag_base, "name": "no", "remote": "t"},
            )["plan"]
            == "unavailable"
        )
        apply(plan({**tag, "action": "unassign", "task": ref(), "base": tag_base}, "remove"))
        assert asyncio.run(dav()) == original
        apply(plan({**pro, "action": "unassign", "task": ref()}, "clear"))
        assert work()["links"]["project_id"] is None
        c.cookies = web
        settings(sdk_catalog_projects_read=False)
        c.cookies = {}
        duplicate = plan(
            {**tag, "action": "create", "remote": "unknown", "name": "hidden-tag"}, "collision"
        )
        assert call("catalog/apply", duplicate) == {
            "status": "pending",
            "reason": "catalog_review",
            "op_id": "collision",
            "duplicate": False,
        }
        c.cookies = web
        assert not review_row("collision")["can_apply"]
        settings(sdk_catalog_tags_read=False)
        for op in ("before", "collision"):
            redacted = review_row(op)
            assert not redacted["can_apply"] and "proposed" not in redacted
            assert decide(redacted) == 409 and decide(redacted, "keep") == 204
        c.cookies = {}
        call("catalog/apply", assign, 403)
        call("catalog/changes", pro, 403)
        h = login(c, other_api_account)
        setup()
        settings(**flags)
        assert not options()
        assert (
            c.patch(
                root + "/settings",
                headers=h,
                json={"items": [{"key": "sdk_catalog_projects", "value": projects[0]}]},
            ).status_code
            >= 400
        )
        foreign = issue(*keys)
        c.cookies = {}
        call("catalog/changes", pro, 403, foreign)


def test_catalog_lookup(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """真实加载目录示例，定点读取不确认游标、不改绑定，不跨来源复用。"""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import event

    from meridian.db.models.tag import Tag
    from meridian.db.models.task_organization import TaskProject

    _install_catalog_example(agenda)
    root = "/api/v1/plugins/" + agenda.name
    tokens = "/api/v1/me/plugin-api-tokens"
    app = create_app(
        integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    )
    first = 2**53 + uuid.uuid4().int % 2**48
    ids = [str(first + i) for i in range(50)]

    async def seed() -> None:
        engine = create_engine(integration_settings)
        try:
            async with session_scope(create_session_factory(engine)) as db:
                uid = await db.scalar(select(User.id).where(User.username == api_account[0]))
                for i, rid in enumerate(ids):
                    # 两类刻意使用同一组长编号和名称，标签显示顺序与主键相反。
                    name = f"item-{i + 1}"
                    db.add(TaskProject(id=int(rid), user_id=uid, name=name))
                    db.add(
                        Tag(
                            id=int(rid),
                            user_id=uid,
                            name=name,
                            display_name=name,
                            sort_order=50 - i,
                        )
                    )
        finally:
            await engine.dispose()

    asyncio.run(seed())
    with TestClient(app) as c:

        def settings(**values: Any) -> None:
            c.patch(
                root + "/settings",
                headers=h,
                json={"items": [{"key": k, "value": v} for k, v in values.items()]},
            ).raise_for_status()

        def enable() -> int:
            c.patch(root + "/enabled", headers=h, json={"enabled": True}).raise_for_status()
            grant = next(
                x["key"]
                for x in c.get(root + "/settings").json()["items"]
                if x["key"].startswith("sdk_grant_")
            )
            calendar = int(
                c.post("/api/v1/calendars", headers=h, json={"name": "lookup"}).json()["id"]
            )
            settings(
                **{
                    grant: True,
                    "sdk_calendar": calendar,
                    "sdk_catalog_projects_read": True,
                    "sdk_catalog_tags_read": True,
                    "sdk_catalog_projects_write": True,
                }
            )
            return calendar

        def issue(*scopes: str) -> dict[str, str]:
            response = c.post(
                tokens,
                headers=h,
                json={
                    "label": "synthetic",
                    "scopes": [agenda.name + ".catalog." + key for key in scopes],
                    "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
                },
            )
            assert response.status_code == 201
            return {"Authorization": "Bearer " + response.json()["token"]}

        writes = []

        def observe(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
            if statement.strip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
                writes.append(True)

        def lookup(
            body: dict[str, Any], status: int = 200, auth: dict[str, str] | None = None
        ) -> dict[str, Any]:
            event.listen(app.state.engine.sync_engine, "before_cursor_execute", observe)
            try:
                response = c.post(root + "/catalog/lookup", json=body, headers=auth or device)
            finally:
                event.remove(app.state.engine.sync_engine, "before_cursor_execute", observe)
            assert not writes
            assert response.status_code == status
            assert response.headers["Cache-Control"] == "private, no-store"
            if status != 200:
                assert "item-" not in response.text and "source-26" not in response.text
            return dict(response.json())

        def call(path: str, body: dict[str, Any]) -> dict[str, Any]:
            response = c.post(root + "/catalog/" + path, headers=device, json=body)
            assert response.status_code == 200
            return dict(response.json())

        h = login(c, api_account)
        calendar = enable()
        settings(sdk_catalog_projects=",".join(ids), sdk_catalog_tags=",".join(ids))
        other_cal = c.post("/api/v1/calendars", headers=h, json={"name": "alternate"}).json()["id"]
        device = issue("projects.read", "projects.write", "tags.read")
        reader = issue("projects.read")
        web = c.cookies
        c.cookies = {}
        identity = root + "/device/identity"
        me = c.get(identity, headers=device).json()
        scope = me["catalog_scope"]
        projects = {"kind": "projects", "scope": scope}
        target = {**projects, "id": ids[25]}
        last = {**projects, "id": ids[49]}

        for kind in ("projects", "tags"):
            stream = {"scope": scope, "kind": kind, "limit": 25}
            preview = call("changes", stream)
            page = call("changes", {**stream, "cursor": preview["next_cursor"]})
            assert len(page["items"]) == 25 and page["has_more"]
            points = [lookup({"scope": scope, "kind": kind, "id": ids[i]}) for i in (25, 49)]
            second = call("changes", {**stream, "cursor": page["next_cursor"]})
            assert not second["has_more"] and len(second["items"]) == 25
            assert points == [second["items"][0], second["items"][-1]]
            assert [v["base"]["id"] for v in points] == [ids[25], ids[49]]
            assert all(v["remote"] is None and v["origin_op_id"] is None for v in points)
        lookup({**target, "cursor": page["next_cursor"]}, 422)
        lookup({**target, "id": int(ids[25])}, 422)
        lookup({**target, "id": "01"}, 422)
        missing = lookup({**target, "id": str(first + 51)}, 404)

        def bind(point: dict[str, str], num: str) -> dict[str, Any]:
            cmd = {
                **projects,
                "action": "bind",
                "remote": "source-" + num,
                "base": lookup(point)["base"],
            }
            return {
                **cmd,
                "op_id": "op-" + num,
                "confirmation": call("preview", cmd)["confirmation"],
            }

        assert call("apply", bind(target, "26"))["status"] == "committed"
        bound = lookup(target)
        assert bound["remote"] == "source-26" and bound["origin_op_id"] == "op-26"
        assert lookup({**target, "kind": "tags"})["remote"] is None
        lookup(target, 403, reader)
        read_scope = c.get(identity, headers=reader).json()["catalog_scope"]
        own = {**target, "scope": read_scope}
        other_row = lookup(own, auth=reader)
        assert other_row["remote"] is None and other_row["origin_op_id"] is None
        assert other_row["base"]["version"] != bound["base"]["version"]
        lookup({**own, "kind": "tags"}, 403, reader)
        assert (
            c.post(
                "/api/v1/plugins/another/catalog/lookup", headers=device, json=target
            ).status_code
            == 403
        )
        old = bind(last, "50")
        last_tag = {**last, "kind": "tags"}
        tag_version = lookup(last_tag)["base"]["version"]

        async def change() -> None:
            engine = create_engine(integration_settings)
            try:
                async with session_scope(create_session_factory(engine)) as db:
                    # 原生独立事务尚未提交，读取不能观测脏版本。
                    item = await db.get(TaskProject, int(ids[49]))
                    tag = await db.get(Tag, int(ids[49]))
                    assert item and tag
                    item.name = "first-after-sort"
                    tag.sort_order = 99
                    await db.flush()
                    replacement = await db.get(TaskProject, int(ids[48]))
                    assert replacement
                    replacement.name = old["base"]["name"]
                    await db.flush()
                    assert lookup(last)["base"] == old["base"]
            finally:
                await engine.dispose()

        asyncio.run(change())
        changed = lookup(last)["base"]
        assert (
            changed["name"] == "first-after-sort" and changed["version"] != old["base"]["version"]
        )
        assert lookup({**projects, "id": ids[48]})["base"]["name"] == "item-50"
        reordered = lookup(last_tag)["base"]
        assert reordered["name"] == "item-50" and reordered["version"] != tag_version
        assert call("apply", old)["status"] == "conflict"
        assert lookup(last)["remote"] is None
        c.cookies = web
        settings(sdk_catalog_projects=",".join(ids[:25] + ids[26:]))
        c.cookies = {}
        assert lookup(target, 404) == missing
        c.cookies = web
        settings(sdk_catalog_projects=",".join(ids), sdk_catalog_projects_read=False)
        c.cookies = {}
        lookup(target, 403)
        c.cookies = web
        settings(sdk_catalog_projects_read=True, sdk_calendar=other_cal)
        c.cookies = {}
        lookup(target, 403)
        new_scope = c.get(identity, headers=device).json()["catalog_scope"]
        assert lookup({**target, "scope": new_scope})["remote"] is None
        c.cookies = web
        settings(sdk_calendar=calendar)
        token_path = tokens + "/" + me["device_id"]
        rotated = c.post(token_path + "/rotate", headers=h)
        assert rotated.status_code == 201
        c.cookies = {}
        lookup(target, 401)
        device = {"Authorization": "Bearer " + rotated.json()["token"]}
        assert lookup(target) == bound
        c.cookies = web
        c.delete(token_path, headers={**h, "If-Match": '"2"'}).raise_for_status()
        c.cookies = {}
        lookup(target, 401)
        h = login(c, other_api_account)
        enable()
        foreign = issue("projects.read")
        c.cookies = {}
        lookup(target, 403, foreign)
        foreign_scope = c.get(identity, headers=foreign).json()["catalog_scope"]
        assert lookup({**target, "scope": foreign_scope}, 404, foreign) == missing
