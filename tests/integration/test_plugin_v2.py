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
from meridian.plugins.declarations import grant_key
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.operations import PluginInstanceStorage, PluginUserOperations
from meridian.plugins.sdk import PluginHost
from meridian.plugins.worker import invoke
from tests.integration.conftest import login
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
