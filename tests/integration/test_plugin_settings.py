"""插件设置 API：管理侧 app_settings，用户侧 user_plugin_settings。"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.config import Settings
from meridian.core.errors import NotFoundError
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.reminder_notification import ReminderNotification, ReminderProviderDelivery
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.reminders.outbox import _delivery_is_enabled
from meridian.domain.reminders.registry import registered_reminder_providers
from meridian.domain.reminders.service import ReminderService
from meridian.domain.users.service import UserService
from meridian.main import create_app
from meridian.plugins import plugin_host
from meridian.plugins.context import clear_plugin_enabled_cache, clear_plugin_schedule_cache
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import csrf_headers, login

pytestmark = pytest.mark.integration

_PLUGIN = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def register(ctx: PluginContext) -> None:
    ctx.register_admin_setting(
        SettingDescriptor(
            key="label",
            type=SettingType.STR,
            default="hello",
            description="管理侧标签",
        )
    )
    ctx.register_admin_setting(
        SettingDescriptor(
            key="mailbox",
            type=SettingType.STR,
            default="",
            description="邮箱密码",
            secret=True,
        )
    )
    ctx.register_admin_setting(
        SettingDescriptor(
            key="api_token",
            type=SettingType.STR,
            default="",
            description="API token",
        )
    )
    ctx.register_user_setting(
        SettingDescriptor(
            key="show_badge",
            type=SettingType.BOOL,
            default=True,
            description="显示徽章",
        )
    )
    ctx.register_user_setting(
        SettingDescriptor(
            key="target_calendar",
            type=SettingType.COLLECTION,
            default=0,
            description="目标日历",
            collection_kind="calendar",
        )
    )
"""

_DYNAMIC_SETTINGS_PLUGIN = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.reminders.registry import registered_reminder_types
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "动态设置"
PLUGIN_VERSION = "1.0.0"

def _settings():
    return tuple(
        SettingDescriptor(
            key=f"priority_{reminder_type.id}",
            type=SettingType.INT,
            default=5,
            minimum=0,
            maximum=10,
            description=reminder_type.name,
        )
        for reminder_type in registered_reminder_types().values()
    )

def register(ctx: PluginContext) -> None:
    ctx.register_user_settings_factory(_settings)
"""

_CUSTOM_REMINDER_PLUGIN = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "自定义提醒"
PLUGIN_VERSION = "1.0.0"

def register(ctx: PluginContext) -> None:
    ctx.register_reminder_type(
        "custom",
        title="自定义提醒",
        description="集成测试类型",
        variables=(),
        title_template="自定义标题",
        body_template="自定义正文",
    )
"""


@pytest.fixture(autouse=True)
def _reset_plugin_runtime() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_schedule_cache()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_schedule_cache()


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


_SCHEDULE_PLUGIN = """\
from meridian.core.job_registry import JobDescriptor
from meridian.core.settings_registry import OnChange, SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

async def tick_handler() -> None:
    pass

def register(ctx: PluginContext) -> None:
    ctx.register_admin_setting(
        SettingDescriptor(
            key="tick_hour",
            type=SettingType.INT,
            default=2,
            minimum=0,
            maximum=23,
            description="tick hour",
            on_change=OnChange.RESCHEDULE_JOBS,
        )
    )
    ctx.register_admin_setting(
        SettingDescriptor(
            key="tick_minute",
            type=SettingType.INT,
            default=17,
            minimum=0,
            maximum=59,
            description="tick minute",
            on_change=OnChange.RESCHEDULE_JOBS,
        )
    )
    ctx.register_job(
        JobDescriptor(
            name="plugin.probe.tick",
            title="Tick",
            description="tick",
            default_cron="17 2 * * *",
            schedule_hour_key="tick_hour",
            schedule_minute_key="tick_minute",
        ),
        tick_handler,
    )
"""


def _plugin_client(settings: Settings, root: Path, plugin_id: str = "probe") -> TestClient:
    folder = root / plugin_id
    folder.mkdir()
    (folder / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


def _dynamic_plugin_client(settings: Settings, root: Path) -> TestClient:
    dynamic_dir = root / "alpha_dynamic_settings"
    dynamic_dir.mkdir()
    (dynamic_dir / "__init__.py").write_text(_DYNAMIC_SETTINGS_PLUGIN, encoding="utf-8")
    reminder_dir = root / "zeta_custom_reminder"
    reminder_dir.mkdir()
    (reminder_dir / "__init__.py").write_text(_CUSTOM_REMINDER_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


def _schedule_plugin_client(settings: Settings, root: Path) -> TestClient:
    (root / "probe").mkdir()
    (root / "probe" / "__init__.py").write_text(_SCHEDULE_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


_WRITABLE_ONLY_PLUGIN = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def register(ctx: PluginContext) -> None:
    ctx.register_user_setting(
        SettingDescriptor(
            key="target_calendar",
            type=SettingType.COLLECTION,
            default=0,
            description="目标日历",
            collection_kind="calendar",
            collection_writable_only=True,
        )
    )
"""


def _writable_only_plugin_client(settings: Settings, root: Path) -> TestClient:
    (root / "probe").mkdir()
    (root / "probe" / "__init__.py").write_text(_WRITABLE_ONLY_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


async def _generated_calendar_for(settings: Settings, username: str) -> int:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = await UserService().get_by_username(session, username)
            collection = await CollectionService().create_with_slug(
                session,
                user_id=user.id,
                collection_type=CollectionType.CALENDAR,
                slug=f"gen-{uuid.uuid4().hex[:8]}",
                name="Generated",
                supported_components=["VEVENT"],
                source_type=SourceType.GENERATED,
                runtime=RuntimeSettings.defaults(),
            )
            return collection.id
    finally:
        await engine.dispose()


def test_plugin_admin_and_user_settings_roundtrip(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        admin_headers = login(client, admin_account)
        listed = client.get("/api/v1/admin/plugins", headers=admin_headers)
        assert listed.status_code == 200, listed.text
        items = listed.json()["items"]
        assert any(item["id"] == "probe" for item in items)

        settings_get = client.get("/api/v1/admin/plugins/probe/settings", headers=admin_headers)
        assert settings_get.status_code == 200, settings_get.text
        keys = {row["key"] for row in settings_get.json()["items"]}
        assert keys == {"enabled", "label", "mailbox", "api_token"}

        patched = client.patch(
            "/api/v1/admin/plugins/probe/settings",
            json={"items": [{"key": "label", "value": "world"}]},
            headers=csrf_headers(client),
        )
        assert patched.status_code == 200, patched.text
        label = next(row for row in patched.json()["items"] if row["key"] == "label")
        assert label["value"] == "world"
        assert label["overridden"] is True

        user_headers = login(client, api_account)
        visible = client.get("/api/v1/plugins", headers=user_headers)
        assert visible.status_code == 200, visible.text
        assert any(item["id"] == "probe" for item in visible.json()["items"])

        user_patch = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "show_badge", "value": False}]},
            headers=csrf_headers(client),
        )
        assert user_patch.status_code == 200, user_patch.text
        badge = next(row for row in user_patch.json()["items"] if row["key"] == "show_badge")
        assert badge["value"] is False

        admin_headers = login(client, admin_account)
        disabled = client.patch(
            "/api/v1/admin/plugins/probe",
            json={"enabled": False},
            headers=admin_headers,
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["enabled"] is False

        hidden = client.get("/api/v1/plugins", headers=user_headers)
        assert hidden.status_code == 200
        assert all(item["id"] != "probe" for item in hidden.json()["items"])
        missing = client.get("/api/v1/plugins/probe/settings", headers=user_headers)
        assert missing.status_code == 404

        still = client.get("/api/v1/admin/plugins", headers=admin_headers)
        probe = next(item for item in still.json()["items"] if item["id"] == "probe")
        assert probe["enabled"] is False


def test_dynamic_user_settings_roundtrip_after_all_plugins_register(
    integration_settings: Settings,
    migrated_database: None,
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _dynamic_plugin_client(integration_settings, tmp_path) as client:
        user_headers = login(client, api_account)
        listed = client.get("/api/v1/plugins", headers=user_headers)
        assert listed.status_code == 200, listed.text
        assert any(item["id"] == "alpha_dynamic_settings" for item in listed.json()["items"])

        key = "priority_plugin_zeta_custom_reminder_custom"
        current = client.get(
            "/api/v1/plugins/alpha_dynamic_settings/settings",
            headers=user_headers,
        )
        assert current.status_code == 200, current.text
        setting = next(item for item in current.json()["items"] if item["key"] == key)
        assert setting["value"] == 5
        assert setting["minimum"] == 0
        assert setting["maximum"] == 10

        patched = client.patch(
            "/api/v1/plugins/alpha_dynamic_settings/settings",
            json={"items": [{"key": key, "value": 8}]},
            headers=csrf_headers(client),
        )
        assert patched.status_code == 200, patched.text
        updated = next(item for item in patched.json()["items"] if item["key"] == key)
        assert updated["value"] == 8


def test_user_enable_toggle_preserves_settings_and_other_account(
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    plugin_id = "multi_user_probe"
    with _plugin_client(integration_settings, tmp_path, plugin_id) as client:
        headers = login(client, api_account)
        settings = f"/api/v1/plugins/{plugin_id}/settings"
        enabled = f"/api/v1/plugins/{plugin_id}/enabled"
        patched = client.patch(
            settings,
            json={"items": [{"key": "show_badge", "value": False}]},
            headers=headers,
        )
        assert patched.status_code == 200, patched.text
        disabled = client.patch(enabled, json={"enabled": False}, headers=headers)
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["enabled"] is False

        def listed_enabled() -> bool:
            listed = client.get("/api/v1/plugins")
            assert listed.status_code == 200, listed.text
            value = next(
                item["enabled"] for item in listed.json()["items"] if item["id"] == plugin_id
            )
            assert isinstance(value, bool)
            return value

        def badge_value() -> bool:
            current = client.get(settings)
            assert current.status_code == 200, current.text
            value = next(
                item["value"] for item in current.json()["items"] if item["key"] == "show_badge"
            )
            assert isinstance(value, bool)
            return value

        assert listed_enabled() is False
        assert badge_value() is False

        login(client, other_api_account)
        assert listed_enabled() is True
        assert badge_value() is True

        headers = login(client, api_account)
        enabled_again = client.patch(enabled, json={"enabled": True}, headers=headers)
        assert enabled_again.status_code == 200, enabled_again.text
        assert enabled_again.json()["enabled"] is True
        assert badge_value() is False


async def test_opt_in_plugin_pages_active_users_and_keeps_legacy_enabled_setting(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, tmp_path: Path
) -> None:
    folder = tmp_path / "opt_in"
    folder.mkdir()
    (folder / "__init__.py").write_text(
        """\
from meridian.core.settings_registry import SettingDescriptor, SettingType

def register(ctx):
    ctx.set_user_enabled_default(False)
    ctx.register_user_setting(SettingDescriptor(
        key="enabled", type=SettingType.BOOL, default=False, description="插件自定义旧设置"
    ))
    ctx.register_user_setting(SettingDescriptor(
        key="calendars", type=SettingType.COLLECTION_LIST, default=[],
        collection_kind="calendar", description="日历集合"
    ))
""",
        encoding="utf-8",
    )
    load_plugins(in_tree_root=tmp_path)
    users = UserService()
    first, second, inactive, deleted, untouched = [
        await users.create_user(
            db_session,
            username=f"plugin-user-{uuid.uuid4().hex[:12]}",
            password="test-pass",
            tzid=TEST_USER_TZID,
            runtime=runtime_settings,
        )
        for _ in range(5)
    ]
    host = plugin_host("opt_in", runtime_settings)
    svc = PluginSettingsService()
    await svc.patch_user(db_session, "opt_in", [("enabled", True, False)], user_id=untouched.id)
    assert not await host.for_user(untouched.id).is_enabled(db_session)
    assert await host.list_enabled_user_ids(db_session) == []

    for user in (first, second, inactive, deleted):
        await svc.set_user_enabled(db_session, "opt_in", user.id, enabled=True)
    inactive.is_active = False
    deleted.deleted_at = get_clock().now()
    await db_session.flush()

    assert await host.list_enabled_user_ids(db_session, limit=1) == [second.id]
    assert await host.list_enabled_user_ids(db_session, before_id=second.id) == [first.id]
    assert await host.list_enabled_user_ids(db_session, before_id=first.id) == []
    assert not await host.for_user(inactive.id).is_enabled(db_session)
    assert not await host.for_user(deleted.id).is_enabled(db_session)
    first_values = await host.for_user(first.id).get_settings(db_session)
    assert first_values == {"enabled": False, "calendars": []}
    first_calendars = first_values["calendars"]
    assert isinstance(first_calendars, list)
    first_calendars.append(123)
    assert await host.for_user(second.id).get_settings(db_session) == {
        "enabled": False,
        "calendars": [],
    }
    with pytest.raises(NotFoundError):
        await host.for_user(untouched.id).get_settings(db_session)


async def test_direct_reminder_rechecks_source_after_enqueue(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    load_plugins()
    user = await UserService().create_user(
        db_session,
        username=f"reminder-user-{uuid.uuid4().hex[:12]}",
        password="test-pass",
        tzid=TEST_USER_TZID,
        runtime=runtime_settings,
    )
    host = plugin_host("example", runtime_settings)
    plugin_notification_id = await host.reminders.send_direct(
        db_session, user.id, "插件提醒", "检查投递状态"
    )
    host_notification_id = await ReminderService().send_test(db_session, user.id)
    provider = registered_reminder_providers()["browser"]

    async def delivery_allowed(notification_id: int | None) -> bool:
        assert notification_id is not None
        notification = await db_session.get(ReminderNotification, notification_id)
        delivery = await db_session.scalar(
            select(ReminderProviderDelivery).where(
                ReminderProviderDelivery.notification_id == notification_id,
                ReminderProviderDelivery.provider_id == provider.id,
            )
        )
        assert notification is not None and delivery is not None
        return await _delivery_is_enabled(db_session, delivery, notification, provider)

    assert await delivery_allowed(plugin_notification_id)
    await PluginSettingsService().set_user_enabled(db_session, "example", user.id, enabled=False)
    assert not await delivery_allowed(plugin_notification_id)
    assert await delivery_allowed(host_notification_id)


def test_user_collection_setting_ownership(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        admin_headers = login(client, admin_account)
        enabled = client.patch(
            "/api/v1/admin/plugins/probe",
            json={"enabled": True},
            headers=csrf_headers(client),
        )
        assert enabled.status_code == 200, enabled.text
        admin_calendar = client.post(
            "/api/v1/calendars", json={"name": "admin cal"}, headers=admin_headers
        )
        assert admin_calendar.status_code == 201, admin_calendar.text
        admin_calendar_id = admin_calendar.json()["id"]

        user_headers = login(client, api_account)
        user_calendar = client.post(
            "/api/v1/calendars", json={"name": "user cal"}, headers=user_headers
        )
        assert user_calendar.status_code == 201, user_calendar.text
        user_calendar_id = user_calendar.json()["id"]

        settings_get = client.get("/api/v1/plugins/probe/settings", headers=user_headers)
        assert settings_get.status_code == 200, settings_get.text
        target = next(
            row for row in settings_get.json()["items"] if row["key"] == "target_calendar"
        )
        assert target["type"] == "collection"
        assert target["collection_kind"] == "calendar"
        assert target["value"] == 0

        own_patch = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": user_calendar_id}]},
            headers=csrf_headers(client),
        )
        assert own_patch.status_code == 200, own_patch.text
        own = next(row for row in own_patch.json()["items"] if row["key"] == "target_calendar")
        assert own["value"] == user_calendar_id

        other_patch = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": admin_calendar_id}]},
            headers=csrf_headers(client),
        )
        assert other_patch.status_code in (404, 422), other_patch.text


def test_unknown_plugin_is_404(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        headers = login(client, admin_account)
        response = client.get("/api/v1/admin/plugins/nope/settings", headers=headers)
        assert response.status_code == 404


def test_admin_plugin_routes_non_admin_is_403(
    integration_settings: Settings,
    migrated_database: None,
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        headers = login(client, api_account)
        listed = client.get("/api/v1/admin/plugins", headers=headers)
        assert listed.status_code == 403


async def test_secret_setting_descriptor_encrypts_and_redacts(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        login(client, admin_account)
        patched = client.patch(
            "/api/v1/admin/plugins/probe/settings",
            json={"items": [{"key": "mailbox", "value": "s3cret-value"}]},
            headers=csrf_headers(client),
        )
        assert patched.status_code == 200, patched.text
        mailbox = next(row for row in patched.json()["items"] if row["key"] == "mailbox")
        assert mailbox["secret"] is True
        assert mailbox["value"] is None

        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                row = await session.get(AppSetting, "plugin.probe.mailbox")
                assert row is not None
                stored = row.value
                assert isinstance(stored, str)
                assert stored != "s3cret-value"
                assert stored.startswith("enc:v1:")
                encrypted_blob = base64.b64decode(stored[len("enc:v1:") :])
                assert len(encrypted_blob) > 1 + 12 + 16

                entries = await PluginSettingsService().list_admin(session, "probe")
                entry = next(item for item in entries if item.key == "mailbox")
                assert entry.secret is True
                assert entry.value == "s3cret-value"

                empty = client.patch(
                    "/api/v1/admin/plugins/probe/settings",
                    json={"items": [{"key": "mailbox", "value": ""}]},
                    headers=csrf_headers(client),
                )
                assert empty.status_code == 200, empty.text
                await session.refresh(row)
                assert row.value == stored

                token = client.patch(
                    "/api/v1/admin/plugins/probe/settings",
                    json={"items": [{"key": "api_token", "value": "tok"}]},
                    headers=csrf_headers(client),
                )
                assert token.status_code == 200, token.text
                token_row = next(r for r in token.json()["items"] if r["key"] == "api_token")
                assert token_row["secret"] is True
                assert token_row["value"] is None
        finally:
            # 后续凭据轮换测试会扫描全部密文，不能留下本例使用的另一把测试密钥的密文。
            try:
                async with session_scope(factory) as session:
                    await session.execute(
                        delete(AppSetting).where(
                            AppSetting.key.in_(["plugin.probe.mailbox", "plugin.probe.api_token"])
                        )
                    )
            finally:
                await engine.dispose()


def test_admin_schedule_setting_updates_scheduler_cache(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _schedule_plugin_client(integration_settings, tmp_path) as client:
        login(client, admin_account)
        patched = client.patch(
            "/api/v1/admin/plugins/probe/settings",
            json={"items": [{"key": "tick_hour", "value": 5}]},
            headers=csrf_headers(client),
        )
        assert patched.status_code == 200, patched.text
        from meridian.plugins.context import plugin_schedule_int

        assert plugin_schedule_int("probe", "tick_hour") == 5
        hour = next(row for row in patched.json()["items"] if row["key"] == "tick_hour")
        assert hour["value"] == 5


async def test_user_collection_setting_writable_only(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _writable_only_plugin_client(integration_settings, tmp_path) as client:
        login(client, admin_account)
        enabled = client.patch(
            "/api/v1/admin/plugins/probe",
            json={"enabled": True},
            headers=csrf_headers(client),
        )
        assert enabled.status_code == 200, enabled.text

        user_headers = login(client, api_account)
        local_cal = client.post(
            "/api/v1/calendars", json={"name": "writable cal"}, headers=user_headers
        )
        assert local_cal.status_code == 201, local_cal.text
        local_cal_id = local_cal.json()["id"]

        user_generated_id = await _generated_calendar_for(integration_settings, api_account[0])
        other_generated_id = await _generated_calendar_for(integration_settings, admin_account[0])

        settings_get = client.get("/api/v1/plugins/probe/settings", headers=user_headers)
        assert settings_get.status_code == 200, settings_get.text
        target = next(
            row for row in settings_get.json()["items"] if row["key"] == "target_calendar"
        )
        assert target["type"] == "collection"
        assert target["collection_kind"] == "calendar"
        assert target["collection_writable_only"] is True
        assert target["value"] == 0

        own_local = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": local_cal_id}]},
            headers=csrf_headers(client),
        )
        assert own_local.status_code == 200, own_local.text
        saved = next(row for row in own_local.json()["items"] if row["key"] == "target_calendar")
        assert saved["value"] == local_cal_id

        own_generated = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": user_generated_id}]},
            headers=csrf_headers(client),
        )
        assert own_generated.status_code == 400, own_generated.text

        other_generated = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": other_generated_id}]},
            headers=csrf_headers(client),
        )
        assert other_generated.status_code in (404, 422), other_generated.text


async def test_user_collection_setting_default_allows_generated(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        login(client, admin_account)
        enabled = client.patch(
            "/api/v1/admin/plugins/probe",
            json={"enabled": True},
            headers=csrf_headers(client),
        )
        assert enabled.status_code == 200, enabled.text

        user_headers = login(client, api_account)
        generated_id = await _generated_calendar_for(integration_settings, api_account[0])

        settings_get = client.get("/api/v1/plugins/probe/settings", headers=user_headers)
        assert settings_get.status_code == 200, settings_get.text
        target = next(
            row for row in settings_get.json()["items"] if row["key"] == "target_calendar"
        )
        assert target["collection_writable_only"] is False

        generated_patch = client.patch(
            "/api/v1/plugins/probe/settings",
            json={"items": [{"key": "target_calendar", "value": generated_id}]},
            headers=csrf_headers(client),
        )
        assert generated_patch.status_code == 200, generated_patch.text
        saved = next(
            row for row in generated_patch.json()["items"] if row["key"] == "target_calendar"
        )
        assert saved["value"] == generated_id


def test_user_sync_is_private_and_requires_enabled_plugin(
    integration_settings: Settings,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    folder = tmp_path / "sync_probe"
    folder.mkdir()
    (folder / "__init__.py").write_text(
        """
async def sync(session, user, runtime):
    return {"updated": 2}

def register(ctx):
    ctx.register_user_sync(sync)
""",
        encoding="utf-8",
    )
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    with TestClient(create_app(settings)) as client:
        headers = login(client, api_account)
        path = "/api/v1/plugins/sync_probe"
        result = client.post(f"{path}/sync", headers=headers)
        assert result.status_code == 200, result.text
        assert result.json()["run_state"]["counts"] == {"updated": 2}
        assert result.json()["can_sync"] is True
        disabled = client.patch(f"{path}/enabled", json={"enabled": False}, headers=headers)
        assert disabled.status_code == 200
        assert disabled.json()["run_state"]["counts"] == {"updated": 2}
        assert client.post(f"{path}/sync", headers=headers).status_code == 404
        from meridian.plugins.loader import get_loaded_plugins

        loaded = get_loaded_plugins().get("sync_probe")
        assert loaded is not None
        loaded.context.user_sync = None
        items = client.get("/api/v1/plugins").json()["items"]
        summary = next(entry for entry in items if entry["id"] == "sync_probe")
        assert not summary["can_sync"] and summary["run_state"]["counts"] == {"updated": 2}
        login(client, other_api_account)
        items = client.get("/api/v1/plugins").json()["items"]
        item = next(entry for entry in items if entry["id"] == "sync_probe")
        assert item["enabled"] and item["run_state"] is None
