"""同一枚 PAT 兼用宿主和插件权限，轮换与撤销沿用旧凭据入口。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.main import create_app
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_TOKENS = "/api/v1/me/plugin-api-tokens"
_STATUS = "/api/v1/plugins/example/status"
_TIME = "/api/v1/time-records/running"


def test_mixed_pat_preserves_exact_authority_across_rotation(
    integration_settings: Settings, api_account: tuple[str, str]
) -> None:
    with TestClient(create_app(integration_settings)) as client:
        csrf = login(client, api_account)
        scopes = ["example.status.read", "host:time.read"]
        issued = client.post(_TOKENS, headers=csrf, json={"label": "desktop", "scopes": scopes})
        assert issued.status_code == 201
        old = issued.json()
        client.cookies.clear()
        bearer = {"Authorization": f"Bearer {old['token']}"}
        assert client.get(_STATUS, headers=bearer).status_code == 200
        assert client.get(_TIME, headers=bearer).status_code == 200
        assert client.get(_TOKENS, headers=bearer).status_code in (401, 403)
        assert client.get("/api/v1/contacts", headers=bearer).status_code == 403

        csrf = login(client, api_account)
        usage = client.get(f"{_TOKENS}/{old['id']}/usage", headers=csrf)
        assert usage.status_code == 200
        routes = {entry["route"] for entry in usage.json()["items"]}
        assert {f"GET {_STATUS}", f"GET {_TIME}"} <= routes
        assert old["token"] not in usage.text
        result = client.post(f"{_TOKENS}/{old['id']}/rotate", headers=csrf)
        assert result.status_code == 201
        new = result.json()
        assert new["id"] == old["id"]
        assert new["expires_at"] == old["expires_at"]
        assert sorted(new["scopes"]) == sorted(scopes)
        client.cookies.clear()
        new_bearer = {"Authorization": f"Bearer {new['token']}"}
        for path in (_STATUS, _TIME):
            assert client.get(path, headers=bearer).status_code == 401
            assert client.get(path, headers=new_bearer).status_code == 200

        csrf = login(client, api_account)
        assert (
            client.delete(f"{_TOKENS}/{new['id']}", headers={**csrf, "If-Match": '"2"'}).status_code
            == 204
        )
        client.cookies.clear()
        for path in (_STATUS, _TIME):
            assert client.get(path, headers=new_bearer).status_code == 401
