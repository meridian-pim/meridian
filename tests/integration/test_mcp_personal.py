"""个人授权的发现、执行、密钥隔离及提交复验。"""

import asyncio
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from meridian.api.v1 import auth
from meridian.core.config import Settings
from meridian.db.models.audit import AuditLog
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.db.session import create_engine, create_session_factory
from meridian.domain.app_settings.service import invalidate_snapshot_cache
from meridian.domain.mcp_tokens.access import validate_scopes
from meridian.domain.plugin_settings import service
from meridian.main import create_app
from meridian.mcp.context import get_session_factory
from tests.integration.conftest import login, mcp_call, parse_mcp_http
from tests.integration.test_mcp_auth import _prime_mcp
from tests.integration.test_mcp_business import _issue, _ok
from tests.integration.test_mcp_scopes import TOKENS, _denied, _names
from tests.integration.test_plugin_v2 import SDK
from tests.integration.test_plugin_v2 import admin_account as admin_account
from tests.integration.test_plugin_v2 import agenda as agenda

pytestmark = pytest.mark.integration
PREF = ["preferences.read", "preferences.write"]
PERMISSIONS = "/api/v1/me/mcp-permissions"
MODES = ("status", "toggle", "options", "configure")


def _grants(c: TestClient, pid: str = "example", modes: tuple[str, ...] = MODES) -> list[str]:
    offered = c.get(PERMISSIONS).json()
    return [offered[f"personal:{pid}:{mode}"] for mode in modes]


def test_preferences(api_client: TestClient, api_account: tuple[str, str], mcp_token: str) -> None:
    c = api_client
    headers = login(c, api_account)
    t = _issue(c, headers, PREF)
    read = _issue(c, headers, PREF[:1])
    assert _names(c, t) == {"preferences_get", "preferences_update"}
    assert _names(c, read) == {"preferences_get"}
    assert not _names(c, mcp_token) & {
        "preferences_get",
        "preferences_update",
        "my_plugins",
        "my_plugin_settings",
        "my_plugin_toggle",
        "my_plugin_update",
    }
    _denied(c, mcp_token, "preferences_get")
    original = _ok(c, t, "preferences_get")
    values = {
        "locale_preference": "en-US",
        "week_start": 7,
        "default_tzid": "America/New_York",
        "calendar_overlap_mode": "separate",
        "time_reminder_lead_minutes": 1440,
    }
    assert set(original["values"]) == values.keys()
    revision = original["revision"]
    _denied(c, read, "preferences_update", revision=revision, changes=values)
    invalid: list[dict[str, object]] = [
        {"locale_preference": "zh"},
        {"default_tzid": "../invalid"},
        {"week_start": True},
        {"time_reminder_lead_minutes": 1441},
        {"week_start": "2"},
        {"calendar_overlap_mode": "x"},
        {"sync_settings": {}},
        {"email": "x"},
        {"is_admin": True},
        {"password": "forbidden"},
    ]
    for bad in invalid:
        _denied(c, t, "preferences_update", revision=revision, changes={"week_start": 2, **bad})
    assert _ok(c, t, "preferences_get") == original
    saved = _ok(c, t, "preferences_update", revision=revision, changes=values)
    assert saved["values"] == values
    _denied(c, t, "preferences_update", revision=revision, changes={"week_start": 1})
    changed = _ok(c, t, "preferences_update", revision=saved["revision"], changes={"week_start": 3})
    assert changed["values"] == {**values, "week_start": 3}
    assert c.patch("/api/v1/me", headers=headers, json={"week_start": 4}).status_code == 200
    _denied(c, t, "preferences_update", revision=changed["revision"], changes=values)
    assert _ok(c, read, "preferences_get")["values"] == {**values, "week_start": 4}


def test_management(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    c = api_client
    headers = login(c, api_account)
    scopes = _grants(c)
    t = _issue(c, headers, scopes)
    assert _names(c, t) == {
        "my_plugins",
        "my_plugin_toggle",
        "my_plugin_settings",
        "my_plugin_update",
    }
    switch = _issue(c, headers, scopes[:2])
    config = _issue(c, headers, scopes[2:])
    assert _names(c, switch) == {"my_plugins", "my_plugin_toggle"}
    assert _names(c, config) == {"my_plugin_settings", "my_plugin_update"}
    _denied(c, switch, "my_plugin_settings", plugin_id="example")
    _denied(c, config, "my_plugins")
    _denied(c, t, "my_plugin_settings", plugin_id="another")
    _denied(c, t, "plugin_example_ping")
    _denied(c, t, "my_plugin_toggle", plugin_id="example", enabled="false", revision="1")
    other_headers = login(c, other_api_account)
    assert (
        c.post(TOKENS, headers=other_headers, json={"label": "wrong", "scopes": scopes}).status_code
        >= 400
    )
    other = _issue(c, other_headers, _grants(c))
    headers = login(c, api_account)
    args = {"plugin_id": "example"}
    current = _ok(c, t, "my_plugin_settings", **args)
    assert current["values"] == {"show_badge": True}
    payload = {**args, "revision": current["revision"], "changes": {"show_badge": False}}
    _denied(c, other, "my_plugin_update", **payload)
    _denied(c, t, "my_plugin_update", **payload, user_id=1)
    for bad in [
        {"show_badge": 1},
        {"show_badge": "false"},
        {"secret": "sensitive-marker"},
        {"show_badge": False, "sdk_home_endpoint": "sensitive-marker"},
        {"plugin.enabled": False},
        {"enabled": False},
        {"sdk_grant_x": True},
        {"show_badge": {"secret": "sensitive-marker"}},
    ]:
        response = mcp_call(c, t, "my_plugin_update", {**payload, "changes": bad})
        assert (
            parse_mcp_http(response)["result"]["isError"]
            and "sensitive-marker" not in response.text
        )
    assert _ok(c, t, "my_plugin_settings", **args) == current
    saved = _ok(c, t, "my_plugin_update", **payload)
    assert saved["values"] == {"show_badge": False}
    _denied(c, t, "my_plugin_update", **payload)
    assert _ok(c, other, "my_plugin_settings", **args)["values"] == {"show_badge": True}
    before = _ok(c, t, "my_plugins")["items"][0]
    _ok(c, t, "my_plugin_toggle", **args, enabled=False, revision=before["revision"])
    assert _names(c, t) == {"my_plugins", "my_plugin_toggle"}
    _denied(c, t, "my_plugin_toggle", **args, enabled=True, revision=before["revision"])
    disabled = _ok(c, t, "my_plugins")["items"][0]
    assert not disabled["enabled"] and _ok(c, other, "my_plugins")["items"][0]["enabled"]
    _ok(c, t, "my_plugin_toggle", **args, enabled=True, revision=disabled["revision"])
    _denied(c, t, "my_plugin_settings", **args)
    assert (
        _ok(c, _issue(c, headers, _grants(c)), "my_plugin_settings", **args)["values"]
        == saved["values"]
    )
    _prime_mcp(write_enabled=False)
    assert _names(c, t) == {"my_plugins"}
    _denied(c, t, "my_plugin_toggle", **args, enabled=False, revision=before["revision"])


async def test_no_secret_loading(
    integration_settings: Settings,
    api_client: TestClient,
    api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = api_client
    headers = login(c, api_account)
    t = _issue(c, headers, _grants(c))
    db = create_engine(integration_settings)
    factory = create_session_factory(db)
    async with factory() as session:
        uid = await session.scalar(
            select(McpToken.user_id).where(McpToken.id == c.get(TOKENS).json()["items"][0]["id"])
        )
        session.add(
            UserPluginSetting(
                user_id=uid, plugin_id="example", key="api_secret", value="synthetic-opaque-marker"
            )
        )
        await session.commit()
    decrypt = Mock(side_effect=AssertionError("unexpected decryption"))
    monkeypatch.setattr(service, "decrypt_plugin_setting", decrypt)
    whole = Mock(side_effect=AssertionError("unexpected bulk read"))
    monkeypatch.setattr(service.PluginSettingsService, "_load_user_stored", whole)
    invalidate_snapshot_cache()
    queries = []

    def observe(
        conn: Any, cur: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if statement.startswith("SELECT") and "user_plugin_settings" in statement:
            queries.append(statement)

    engine = get_session_factory().kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", observe)
    try:
        assert "my_plugin_settings" in _names(c, t)
        current = _ok(c, t, "my_plugin_settings", plugin_id="example")
        assert "marker" not in str(current)
        _ok(
            c,
            t,
            "my_plugin_update",
            plugin_id="example",
            revision=current["revision"],
            changes={"show_badge": False},
        )
        _denied(
            c,
            t,
            "my_plugin_update",
            plugin_id="example",
            revision=current["revision"],
            changes={"api_secret": None},
        )
        assert queries and all(
            "user_plugin_settings.key" in sql.partition("FROM")[2] for sql in queries
        )
        decrypt.assert_not_called()
        whole.assert_not_called()
    finally:
        event.remove(engine, "before_cursor_execute", observe)
        async with factory() as session:
            audit = list(
                await session.scalars(
                    select(AuditLog.detail)
                    .where(AuditLog.user_id == uid, AuditLog.action == "mcp.my_plugin_update")
                    .order_by(AuditLog.id)
                )
            )
            assert audit == [{"ok": True}, {"ok": False}]
            secret = await session.scalar(
                select(UserPluginSetting).where(
                    UserPluginSetting.user_id == uid, UserPluginSetting.key == "api_secret"
                )
            )
            assert secret is not None and secret.value == "synthetic-opaque-marker"
            await session.delete(secret)
            await session.commit()
        await db.dispose()


@pytest.mark.parametrize("modified", [False, True])
def test_sdk_consent(
    modified: bool,
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    admin_account: tuple[str, str],
) -> None:
    root = agenda.rename(agenda.parent / "calendar_tools")
    for name in ("meridian.toml", "plugin.py"):
        shutil.copyfile(SDK / "examples/calendar_tools" / name, root / name)
    if modified:
        with (root / "meridian.toml").open("a") as manifest:
            manifest.write("""
[[settings]]
key = "account"
description = "账号"
default = ""

[[settings]]
key = "api_secret"
description = "模拟凭据"
secret = true
bound_to = ["account"]
default = ""

[[settings]]
key = "trust_device"
description = "模拟设备绑定"
default = false
""")
    next(root.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA")).write_text(
        "Name: meridian-sdk\nVersion: 2.1.0\n"
    )
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": root.parent})
    with TestClient(create_app(settings)) as c:
        pid = root.name
        base = f"/api/v1/plugins/{pid}"

        def admin(key: str, value: object) -> None:
            assert (
                c.patch(
                    f"/api/v1/admin/plugins/{pid}/settings",
                    headers=login(c, admin_account),
                    json={"items": [{"key": key, "value": value}]},
                ).status_code
                == 200
            )

        h = login(c, api_account)
        grant = next(
            i["key"]
            for i in c.get(base + "/settings").json()["items"]
            if i["key"].startswith("sdk_grant_")
        )

        def consent(value: bool) -> None:
            assert (
                c.patch(
                    base + "/settings", headers=h, json={"items": [{"key": grant, "value": value}]}
                ).status_code
                == 200
            )

        assert f"personal:{pid}:toggle" not in c.get(PERMISSIONS).json()
        consent(True)
        if modified:
            # 插件 ID、版本和原有选项相同，但增加连接及可伪装成普通布尔值的绑定选项。
            assert (
                c.patch(
                    base + "/settings",
                    headers=h,
                    json={
                        "items": [
                            {"key": "account", "value": "synthetic"},
                            {"key": "api_secret", "value": "synthetic-fixture"},
                        ]
                    },
                ).status_code
                == 200
            )
            assert c.patch(base + "/enabled", headers=h, json={"enabled": True}).status_code == 200
            assert {k for k in c.get(PERMISSIONS).json() if k.startswith(f"personal:{pid}:")} == {
                f"personal:{pid}:status"
            }
            status = _issue(c, h, _grants(c, pid, ("status",)))
            assert _names(c, status) == {"my_plugins"}
            before = _ok(c, status, "my_plugins")["items"][0]
            assert before["enabled"] and not before["can_toggle"]
            _denied(
                c,
                status,
                "my_plugin_toggle",
                plugin_id=pid,
                revision=before["revision"],
                enabled=False,
            )
            _denied(
                c,
                status,
                "my_plugin_update",
                plugin_id=pid,
                revision="1",
                changes={"account": "", "trust_device": True},
            )
            assert _ok(c, status, "my_plugins")["items"] == [before]
            rows = {i["key"]: i for i in c.get(base + "/settings").json()["items"]}
            assert rows["api_secret"]["overridden"] and rows["account"]["value"] == "synthetic"
            assert not rows["trust_device"]["value"]
            assert (
                c.patch(
                    base + "/settings",
                    headers=h,
                    json={"items": [{"key": "api_secret", "unset": True}]},
                ).status_code
                == 200
            )
            return
        t = _issue(c, h, _grants(c, pid, MODES[:2]))
        off = _ok(c, t, "my_plugins")["items"][0]
        assert not off["enabled"]
        _ok(c, t, "my_plugin_toggle", plugin_id=pid, enabled=True, revision=off["revision"])
        full = _issue(c, h, _grants(c, pid))
        item = _ok(c, full, "my_plugin_settings", plugin_id=pid)
        payload = {"revision": item["revision"], "plugin_id": pid}
        for bad in [
            {"page_size": False},
            {"page_size": 101},
            {"display_mode": "url"},
            {"sdk_policy": "默认开启"},
            {grant: False},
        ]:
            _denied(c, full, "my_plugin_update", **payload, changes=bad)
        assert (
            _ok(
                c,
                full,
                "my_plugin_update",
                **payload,
                changes={"page_size": 1, "display_mode": "compact"},
            )["values"]["page_size"]
            == 1
        )
        consent(False)
        consent(True)
        assert not _names(c, full) and not _names(c, t)
        admin("sdk_policy", "强制开启")
        h = login(c, api_account)
        assert f"personal:{pid}:toggle" not in c.get(PERMISSIONS).json()
        forced = _issue(c, h, _grants(c, pid, ("status", "options")))
        assert _ok(c, forced, "my_plugins")["items"][0]["forced"]
        admin("enabled", False)
        assert not _names(c, forced)
        admin("enabled", True)
        assert not _names(c, forced)
        admin("sdk_policy", "默认关闭")


def test_toggle_recheck(
    api_client: TestClient, api_account: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = api_client
    h = login(c, api_account)
    grants = _grants(c)
    row = c.post(TOKENS, headers=h, json={"label": "race", "scopes": grants}).json()
    token = row["token"]
    observer = _issue(c, h, grants)
    before = _ok(c, token, "my_plugins")["items"][0]
    save = service.PluginSettingsService.set_user_enabled
    called = False

    async def interrupt(*args: Any, **kwargs: Any) -> Any:
        nonlocal called
        result = await save(*args, **kwargs)
        async with get_session_factory()() as separate:
            stored = await separate.get(McpToken, row["id"])
            stored.scopes = []
            stored.scope_version += 1
            await separate.commit()
            stored.scopes = grants
            stored.scope_version += 1
            await separate.commit()
        called = True
        return result

    monkeypatch.setattr(service.PluginSettingsService, "set_user_enabled", interrupt)
    _denied(
        c,
        token,
        "my_plugin_toggle",
        plugin_id="example",
        revision=before["revision"],
        enabled=False,
    )
    assert called and _ok(c, observer, "my_plugins")["items"] == [before]


def test_scope_edit_during_toggle(
    api_client: TestClient, api_account: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """持启停策略锁时并发收窄授权，网页应等启停提交再锁令牌。"""
    c = api_client
    h = login(c, api_account)
    grants = _grants(c)
    row = c.post(TOKENS, headers=h, json={"label": "toggle", "scopes": grants}).json()
    token = row["token"]
    before = _ok(c, token, "my_plugins")["items"][0]
    toggled, validating = Event(), Event()
    save = service.PluginSettingsService.set_user_enabled

    async def pause(*args: Any, **kwargs: Any) -> Any:
        result = await save(*args, **kwargs)
        toggled.set()
        assert await asyncio.to_thread(validating.wait, 10)
        return result

    async def signal(*args: Any, **kwargs: Any) -> None:
        validating.set()
        await validate_scopes(*args, **kwargs)

    monkeypatch.setattr(service.PluginSettingsService, "set_user_enabled", pause)
    monkeypatch.setattr(auth, "validate_scopes", signal)
    with ThreadPoolExecutor(max_workers=1) as worker:
        toggle = worker.submit(
            _ok,
            c,
            token,
            "my_plugin_toggle",
            plugin_id="example",
            revision=before["revision"],
            enabled=False,
        )
        assert toggled.wait(10)
        response = c.put(
            f"{TOKENS}/{row['public_id']}/scopes",
            headers=h,
            json={"scope_version": 1, "scopes": grants[:1]},
        )
        assert response.status_code == 204
        assert not toggle.result(timeout=10)["enabled"]
    assert _names(c, token) == {"my_plugins"}
    assert not _ok(c, token, "my_plugins")["items"][0]["enabled"]
