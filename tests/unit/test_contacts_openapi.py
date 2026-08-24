"""联系人 / 集合 REST 的 OpenAPI 组件必须是具名、有字段的 schema。"""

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
    if not isinstance(ref, str) or not ref.startswith("#/components/schemas/"):
        return schema
    name = ref.rsplit("/", 1)[-1]
    resolved = spec["components"]["schemas"][name]
    assert isinstance(resolved, dict)
    return resolved


def _json_schema(spec: dict[str, Any], path: str, method: str, status: str) -> dict[str, Any]:
    content = spec["paths"][path][method]["responses"][status]["content"]
    return _resolve(spec, content["application/json"]["schema"])


def _item_schema(spec: dict[str, Any], page: dict[str, Any]) -> dict[str, Any]:
    items = page["properties"]["items"]
    assert items.get("type") == "array"
    return _resolve(spec, items["items"])


def _enum(spec: dict[str, Any], prop: dict[str, Any]) -> list[object]:
    values = _resolve(spec, prop).get("enum")
    assert isinstance(values, list)
    return values


def test_contacts_list_openapi_uses_typed_page(settings: Settings) -> None:
    spec = _spec(settings)
    ref = spec["paths"]["/api/v1/contacts"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert ref.get("$ref") == "#/components/schemas/PageOut_ContactListItemOut_"
    page = _json_schema(spec, "/api/v1/contacts", "get", "200")
    item = _item_schema(spec, page)
    assert set(item["properties"]) >= {
        "id",
        "display_name",
        "sort_name",
        "organization",
        "nickname",
        "notes",
        "job_title",
        "email",
        "phone",
        "tags",
        "has_photo",
        "collection_id",
    }
    assert item["properties"]["id"]["type"] == "integer"
    assert "next_cursor" in page["properties"]


def test_contact_detail_openapi_has_raw_and_unstructured(settings: Settings) -> None:
    spec = _spec(settings)
    schema = _json_schema(spec, "/api/v1/contacts/{resource_id}", "get", "200")
    props = schema["properties"]
    assert props["raw_data"]["type"] == "string"
    extra = _resolve(spec, props["unstructured_properties"]["items"])
    assert set(extra["properties"]) >= {"name", "value", "params", "group"}
    dates = _resolve(spec, props["dates"]["items"])
    assert _enum(spec, dates["properties"]["kind"]) == ["birthday", "anniversary", "custom"]


def test_contact_photo_put_openapi_is_etag_object(settings: Settings) -> None:
    spec = _spec(settings)
    schema = _json_schema(spec, "/api/v1/contacts/{resource_id}/photo", "put", "200")
    assert set(schema["properties"]) == {"etag"}
    assert schema["properties"]["etag"]["type"] == "string"


def test_contact_photo_get_openapi_is_binary(settings: Settings) -> None:
    spec = _spec(settings)
    content = spec["paths"]["/api/v1/contacts/{resource_id}/photo"]["get"]["responses"]["200"][
        "content"
    ]
    assert "image/jpeg" in content
    assert "image/png" in content
    assert "image/webp" in content
    assert "application/json" not in content
