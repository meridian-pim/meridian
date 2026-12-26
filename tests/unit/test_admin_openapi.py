"""管理端新增路由的 OpenAPI：参数化 PageOut、密钥只出现在签发响应。"""

from __future__ import annotations

from typing import Any

import pytest

from meridian.core.config import Settings
from meridian.main import create_app

pytestmark = pytest.mark.unit


def _spec(settings: Settings) -> dict[str, Any]:
    return create_app(settings).openapi()


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
        resolved = spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]
        assert isinstance(resolved, dict)
        return resolved
    return schema


def _page_item(spec: dict[str, Any], path: str, method: str = "get") -> dict[str, Any]:
    content = spec["paths"][path][method]["responses"]["200"]["content"]["application/json"]
    page = _resolve(spec, content["schema"])
    items = page["properties"]["items"]
    assert items.get("type") == "array"
    item = _resolve(spec, items["items"])
    assert item.get("properties")
    return item


def test_admin_list_routes_use_parameterized_page_out(settings: Settings) -> None:
    spec = _spec(settings)
    users_ref = spec["paths"]["/api/v1/admin/users"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert users_ref.endswith("PageOut_AdminUserOut_")
    audit_ref = spec["paths"]["/api/v1/admin/audit"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert audit_ref.endswith("PageOut_AdminAuditEntryOut_")
    history_ref = spec["paths"]["/api/v1/admin/history"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert history_ref.endswith("PageOut_AdminHistoryEntryOut_")
    collections_ref = spec["paths"]["/api/v1/admin/collections"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]["$ref"]
    assert collections_ref.endswith("PageOut_AdminCollectionOut_")
    dav_log_ref = spec["paths"]["/api/v1/admin/dav-requests"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert dav_log_ref.endswith("PageOut_DavRequestLogOut_")
    sync_runs_ref = spec["paths"]["/api/v1/admin/sync-runs"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert sync_runs_ref.endswith("PageOut_AdminSyncRunOut_")
    sync_run = _page_item(spec, "/api/v1/admin/sync-runs")
    assert set(sync_run["properties"]) == {
        "id",
        "source_id",
        "started_at",
        "finished_at",
        "outcome",
        "created_count",
        "updated_count",
        "deleted_count",
        "error",
    }
    outcome = _resolve(spec, sync_run["properties"]["outcome"])
    assert set(outcome.get("enum") or []) == {"success", "failure", "incomplete"}
    run_params = spec["paths"]["/api/v1/admin/sync-runs"]["get"]["parameters"]
    run_names = {item["name"] for item in run_params if isinstance(item, dict)}
    assert run_names >= {"limit", "cursor", "source_id", "outcome"}

    resource = spec["paths"]["/api/v1/admin/resources/{resource_id}"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]["$ref"]
    resource_schema = spec["components"]["schemas"][resource.rsplit("/", 1)[-1]]
    assert set(resource_schema["properties"]) == {
        "id",
        "collection_id",
        "href",
        "uid",
        "component_type",
        "content_type",
        "etag",
        "version_count",
        "raw_ical",
        "raw_vcard",
        "size_bytes",
        "source_type",
        "deleted_at",
    }
    delete_coll = spec["paths"]["/api/v1/admin/collections/{collection_id}"]["delete"]
    assert "204" in delete_coll["responses"]
    restore_ref = spec["paths"]["/api/v1/admin/collections/{collection_id}/restore"]["post"][
        "responses"
    ]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert restore_ref.endswith("AdminCollectionOut")
    dav = _page_item(spec, "/api/v1/admin/dav-requests")
    assert set(dav["properties"]) == {
        "id",
        "user_id",
        "method",
        "path",
        "depth",
        "status_code",
        "duration_ms",
        "request_body",
        "response_body",
        "user_agent",
        "created_at",
    }
    assert "authorization" not in {key.lower() for key in dav["properties"]}
    assert "headers" not in dav["properties"]
    params = spec["paths"]["/api/v1/admin/dav-requests"]["get"]["parameters"]
    names = {item["name"] for item in params if isinstance(item, dict)}
    assert names >= {
        "limit",
        "cursor",
        "user_id",
        "method",
        "status_code",
        "path",
        "since",
        "until",
    }

    clients_ref = spec["paths"]["/api/v1/admin/dav-clients"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    assert clients_ref.endswith("PageOut_AdminDavClientOut_")
    client = _page_item(spec, "/api/v1/admin/dav-clients")
    assert set(client["properties"]) == {
        "user_agent",
        "request_count",
        "last_seen_at",
        "client_profile",
    }
    profile = _resolve(spec, client["properties"]["client_profile"])
    assert set(profile.get("enum") or []) == {
        "apple",
        "korganizer",
        "android_generic",
        "legacy",
        "default",
    }
    client_params = spec["paths"]["/api/v1/admin/dav-clients"]["get"]["parameters"]
    client_names = {item["name"] for item in client_params if isinstance(item, dict)}
    assert client_names >= {"limit", "cursor"}

    locks_ref = spec["paths"]["/api/v1/admin/rate-limit-locks"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]["$ref"]
    assert locks_ref.endswith("PageOut_AdminRateLimitLockOut_")
    lock = _page_item(spec, "/api/v1/admin/rate-limit-locks")
    assert set(lock["properties"]) == {"identity", "locked_until"}
    lock_params = spec["paths"]["/api/v1/admin/rate-limit-locks"]["get"]["parameters"]
    lock_names = {item["name"] for item in lock_params if isinstance(item, dict)}
    assert lock_names >= {"limit", "cursor"}


def test_credential_issuance_is_self_service_and_admin_routes_are_read_only(
    settings: Settings,
) -> None:
    spec = _spec(settings)
    for credential_path in (
        "/api/v1/admin/dav-credentials",
        "/api/v1/admin/mcp-tokens",
        "/api/v1/admin/widget-tokens",
        "/api/v1/admin/plugin-api-tokens",
    ):
        assert "get" in spec["paths"][credential_path]
        assert "post" not in spec["paths"][credential_path]
        item_path = (
            credential_path + "/{credential_id}"
            if credential_path.endswith("dav-credentials")
            else credential_path + "/{token_id}"
        )
        assert "delete" in spec["paths"][item_path]
        assert "patch" not in spec["paths"][item_path]

    owner_paths = {
        "/api/v1/me/dav-credentials": "password",
        "/api/v1/me/mcp-tokens": "token",
        "/api/v1/me/widget-tokens": "token",
        "/api/v1/me/plugin-api-tokens": "token",
    }
    for path, secret_field in owner_paths.items():
        assert "get" in spec["paths"][path]
        created_ref = spec["paths"][path]["post"]["responses"]["201"]["content"][
            "application/json"
        ]["schema"]["$ref"]
        created = spec["components"]["schemas"][created_ref.rsplit("/", 1)[-1]]
        assert secret_field in created["properties"]
        list_ref = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["$ref"]
        page = spec["components"]["schemas"][list_ref.rsplit("/", 1)[-1]]
        item = spec["components"]["schemas"][
            page["properties"]["items"]["items"]["$ref"].rsplit("/", 1)[-1]
        ]
        assert secret_field not in item["properties"]
        assert "token_hash" not in item["properties"]

    assert "/api/v1/me/plugin-api-permissions" in spec["paths"]


def test_admin_history_change_type_is_closed(settings: Settings) -> None:
    spec = _spec(settings)
    item = _page_item(spec, "/api/v1/admin/history")
    change = _resolve(spec, item["properties"]["change_type"])
    assert change.get("enum") == ["create", "update", "delete", "restore"]
    source = _resolve(spec, item["properties"]["source"])
    assert set(source.get("enum") or []) == {
        "dav",
        "compat",
        "rest",
        "mcp",
        "sync",
        "job",
        "import",
    }
    assert "raw_data" not in item["properties"]
    assert "content_hash" not in item["properties"]
