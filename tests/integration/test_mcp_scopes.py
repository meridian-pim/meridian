"""通过网页会话签发，使用 HTTP MCP 发现、直调和复验。"""

import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.mcp_token import McpToken
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.domain.events.write import EventWriteService
from meridian.domain.highlights.service import HighlightsService
from meridian.main import create_app
from meridian.mcp.context import get_session_factory
from meridian.plugins.declarations import read_declaration
from tests.integration.conftest import (
    login,
    mcp_call,
    mcp_envelope,
    mcp_headers,
    mcp_structured,
    parse_mcp_http,
)
from tests.integration.test_plugin_v2 import SDK
from tests.integration.test_plugin_v2 import admin_account as admin_account
from tests.integration.test_plugin_v2 import agenda as agenda

pytestmark = pytest.mark.integration
TOKENS = "/api/v1/me/mcp-tokens"
EVENT: dict[str, object] = {"summary": "scope-check", "dtstart": "2027-01-02T09:00:00+08:00"}


def _names(client: TestClient, token: str) -> set[str]:
    response = client.post(
        "/mcp", headers=mcp_headers(token, "tools/list"), json=mcp_envelope("tools/list")
    )
    return {tool["name"] for tool in parse_mcp_http(response)["result"]["tools"]}


def _denied(client: TestClient, token: str, name: str, **args: Any) -> None:
    response = mcp_call(client, token, name, args)
    assert parse_mcp_http(response)["result"]["isError"] is True
    assert token not in response.text


def test_scope_replacement(
    api_client: TestClient, api_account: tuple[str, str], other_api_account: tuple[str, str]
) -> None:
    client = api_client
    headers = login(client, api_account)
    for scopes in [["events.write"], ["host:tasks.read"], ["admin.read"], ["*"], None]:
        assert (
            client.post(
                TOKENS, headers=headers, json={"label": "bad", "scopes": scopes}
            ).status_code
            >= 400
        )
    invalid = client.post(
        TOKENS,
        headers=headers,
        json={"label": "bad", "scopes": [{"secret": "sentinel-credential"}]},
    )
    assert invalid.status_code == 422 and "sentinel-credential" not in invalid.text
    old = client.post(TOKENS, headers=headers, json={"label": "old"}).json()
    assert old["legacy"] and "event_create" in _names(client, old["token"])
    _denied(client, old["token"], "search", kinds=["time_record"])
    row = client.post(
        TOKENS, headers=headers, json={"label": "new", "scopes": ["events.read"]}
    ).json()
    token = row["token"]
    assert _names(client, token) == {"event_search", "event_get", "event_history"}
    _denied(client, token, "event_create", **EVENT)
    _denied(client, token, "search")
    path = f"{TOKENS}/{row['public_id']}"
    payload = {"scope_version": 1, "scopes": ["tasks.read"]}
    other = login(client, other_api_account)
    assert client.put(path + "/scopes", headers=other, json=payload).status_code >= 400
    outsider = client.post(TOKENS, headers=other, json={"label": "other"}).json()
    resource = mcp_structured(mcp_call(client, outsider["token"], "event_create", EVENT))
    _denied(client, token, "event_get", id=str(resource["id"]))
    headers = login(client, api_account)
    assert client.put(path + "/scopes", headers=headers, json=payload).status_code == 204
    assert _names(client, token) == {"todo_search", "todo_get", "todo_history"}
    _denied(client, token, "event_get", id="1")
    assert client.put(path + "/scopes", headers=headers, json=payload).status_code >= 400
    rotated = client.post(path + "/rotate", headers=headers).json()
    assert rotated["scopes"] == payload["scopes"]
    assert mcp_call(client, token, "todo_search").status_code == 401
    assert (
        client.put(
            path + "/scopes", headers=headers, json={"scope_version": 2, "scopes": []}
        ).status_code
        >= 400
    )
    assert (
        client.put(
            path + "/scopes",
            headers={**headers, "If-Match": '"2"'},
            json={"scope_version": 2, "scopes": []},
        ).status_code
        == 204
    )
    assert _names(client, rotated["token"]) == set()


@pytest.mark.parametrize("change", ["revoke", "rotate", "narrow_reopen", "policy_reopen"])
def test_commit_rechecks(
    api_client: TestClient,
    api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    headers = login(api_client, api_account)
    row = api_client.post(TOKENS, headers=headers, json={"label": "race"}).json()
    observer = api_client.post(TOKENS, headers=headers, json={"label": "observer"}).json()
    create = EventWriteService.create
    invoked = False

    async def interrupt(*args: Any, **kwargs: Any) -> Any:
        nonlocal invoked
        result = await create(*args, **kwargs)
        async with get_session_factory()() as separate:
            token = await separate.get(McpToken, row["id"])
            if change == "policy_reopen":
                policy = AppSetting(key="mcp.write_enabled", value=False)
                separate.add(policy)
                await separate.commit()
                await separate.delete(policy)
            elif change == "rotate":
                token.key_version += 1
            elif change == "revoke":
                token.revoked_at = token.created_at
            else:
                token.scopes = []
                token.scope_version += 1
                await separate.commit()
                token.scopes = row["scopes"]
                token.scope_version += 1
            await separate.commit()
        invoked = True
        return result

    monkeypatch.setattr(EventWriteService, "create", interrupt)
    _denied(api_client, row["token"], "event_create", **EVENT)
    assert invoked
    assert not mcp_structured(
        mcp_call(api_client, observer["token"], "event_search", {"query": "scope-check"})
    )["items"]


def test_declared_calendar(
    agenda: Path,
    integration_settings: Settings,
    api_account: tuple[str, str],
    admin_account: tuple[str, str],
) -> None:
    sample = SDK / "examples/calendar_tools"
    for name in ("plugin.py", "meridian.toml"):
        shutil.copyfile(sample / name, agenda / name)
    metadata = next(agenda.glob(".venv/lib/python*/site-packages/*.dist-info/METADATA"))
    manifest = agenda / "meridian.toml"
    original = manifest.read_text()
    with pytest.raises(ValueError):
        read_declaration(agenda)
    metadata.write_text("Name: meridian-sdk\nVersion: 2.1.0\n")
    for invalid in (
        original.replace('"read"', '"write"'),
        original.replace('"id"', '"credential"'),
        original + 'url = "https://invalid.example"',
        original.replace('"limit"', '"callback"'),
        original.replace("calendar.list", "settings.list"),
        original.replace("authorization_version = 1", "authorization_version = true"),
    ):
        manifest.write_text(invalid)
        with pytest.raises(ValueError):
            read_declaration(agenda)
    manifest.write_text(original)
    settings = integration_settings.model_copy(update={"meridian_plugins_dir": agenda.parent})
    name = f"plugin_{agenda.name}_calendars"
    with TestClient(create_app(settings)) as client:
        admin = login(client, admin_account)
        base = f"/api/v1/plugins/{agenda.name}"
        assert (
            client.patch(
                f"/api/v1/admin/plugins/{agenda.name}/settings",
                headers=admin,
                json={"items": [{"key": "sdk_policy", "value": "强制开启"}]},
            ).status_code
            == 200
        )
        headers = login(client, api_account)
        key = next(
            i["key"]
            for i in client.get(base + "/settings").json()["items"]
            if i["key"].startswith("sdk_grant_")
        )

        def grant(enabled: bool) -> None:
            assert (
                client.patch(
                    base + "/settings",
                    headers=headers,
                    json={"items": [{"key": key, "value": enabled}]},
                ).status_code
                == 200
            )

        endpoint = "/api/v1/me/mcp-permissions"
        assert name not in client.get(endpoint).json()
        grant(True)
        scope = client.get(endpoint).json()[name]
        old = client.post(TOKENS, headers=headers, json={"label": "old"}).json()["token"]
        assert name not in _names(client, old)
        _denied(client, old, name)
        body = {"label": "plugin", "scopes": [scope, "calendars.read"]}
        token = client.post(TOKENS, headers=headers, json=body).json()["token"]
        assert name in _names(client, token)
        result = mcp_structured(mcp_call(client, token, name, {"limit": 1}))
        assert len(result["calendars"]) == 1
        assert set(result["calendars"][0]) == {"id", "name"}
        runtime = RuntimeSettings.defaults()
        prime_snapshot_cache(
            replace(runtime, mcp=replace(runtime.mcp, max_limit=1, default_limit=1))
        )
        assert len(mcp_structured(mcp_call(client, token, name, {"limit": 100}))["calendars"]) == 1
        _denied(client, token, name, limit=101)
        _denied(client, token, name, user_id=99)
        grant(False)
        _denied(client, token, name)
        grant(True)
        assert name not in _names(client, token)
        _denied(client, token, name)
        assert client.post(TOKENS, headers=headers, json=body).status_code >= 400


async def test_generated_events_require_contacts(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
    mcp_token: str,
) -> None:
    contact = mcp_structured(
        mcp_call(
            api_client,
            mcp_token,
            "contact_create",
            {"fn": "ScopeBirthday", "birthday": "1990-05-01"},
        )
    )
    engine = create_engine(integration_settings)
    try:
        async with session_scope(create_session_factory(engine)) as session:
            await HighlightsService(RuntimeSettings.defaults()).reconcile_contact(
                session, int(contact["id"])
            )
    finally:
        await engine.dispose()
    args: dict[str, object] = {"query": "ScopeBirthday", "source": "generated"}
    event = mcp_structured(mcp_call(api_client, mcp_token, "event_search", args))["items"][0]
    headers = login(api_client, api_account)
    for original in (True, False):
        token = api_client.post(
            TOKENS,
            headers=headers,
            json={
                "label": "limited",
                "show_original": original,
                "scopes": ["events.read", "tasks.read"],
            },
        ).json()["token"]
        for query in (
            args,
            {"query": "ScopeBirthday"},
            {"start": "2027-05-01", "end": "2027-05-02"},
        ):
            assert (
                mcp_structured(mcp_call(api_client, token, "event_search", dict(query)))["items"]
                == []
            )
        for name in ("event_get", "event_history", "overlay_status"):
            _denied(api_client, token, name, id=str(event["id"]))


def test_committed_write_survives_later_revocation(
    api_client: TestClient, api_account: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = login(api_client, api_account)
    row = api_client.post(TOKENS, headers=headers, json={"label": "after-commit"}).json()

    async def after_commit(session: Any) -> None:
        async with get_session_factory()() as other:
            token = await other.get(McpToken, row["id"])
            token.revoked_at = token.created_at
            await other.commit()

    monkeypatch.setattr("meridian.mcp.context.run_after_commit_hooks", after_commit)
    result = mcp_structured(mcp_call(api_client, row["token"], "event_create", EVENT))
    assert result["summary"] == EVENT["summary"]
    assert (
        mcp_call(api_client, row["token"], "event_get", {"id": str(result["id"])}).status_code
        == 401
    )
