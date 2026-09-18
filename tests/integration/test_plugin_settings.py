"""插件设置 API：管理侧 app_settings，用户侧 user_plugin_settings。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.main import create_app
from meridian.plugins.context import clear_plugin_enabled_cache
from meridian.plugins.loader import reset_loaded_plugins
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
    ctx.register_user_setting(
        SettingDescriptor(
            key="show_badge",
            type=SettingType.BOOL,
            default=True,
            description="显示徽章",
        )
    )
"""


@pytest.fixture(autouse=True)
def _reset_plugin_runtime() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()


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


def _plugin_client(settings: Settings, root: Path) -> TestClient:
    (root / "probe").mkdir()
    (root / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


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
        assert keys == {"enabled", "label"}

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
        badge = user_patch.json()["items"][0]
        assert badge["key"] == "show_badge"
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
