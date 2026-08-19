"""日历 / 通讯录列表的 OpenAPI 使用具名 CollectionOut，source_type 为闭集。"""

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


def _enum(spec: dict[str, Any], prop: dict[str, Any]) -> list[object]:
    values = _resolve(spec, prop).get("enum")
    assert isinstance(values, list)
    return values


def _list_item(spec: dict[str, Any], path: str) -> dict[str, Any]:
    schema = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    page = _resolve(spec, schema)
    items = page["properties"]["items"]
    assert items.get("type") == "array"
    item = _resolve(spec, items["items"])
    assert item.get("properties")
    return item


def test_calendars_list_openapi_uses_collection_out(settings: Settings) -> None:
    spec = _spec(settings)
    ref = spec["paths"]["/api/v1/calendars"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert ref.get("$ref") == "#/components/schemas/PageOut_CollectionOut_"
    item = _list_item(spec, "/api/v1/calendars")
    props = item["properties"]
    assert set(props) >= {
        "id",
        "type",
        "slug",
        "name",
        "source_type",
        "writable",
        "dav_url",
        "compat_url",
        "resource_count",
    }
    assert _enum(spec, props["source_type"]) == ["local", "external", "generated"]
    assert _enum(spec, props["type"]) == ["calendar", "addressbook"]
    assert props["dav_url"]["type"] == "string"
    assert props["compat_url"]["type"] == "string"
    assert props["resource_count"]["type"] == "integer"


def test_addressbooks_list_openapi_matches_calendars(settings: Settings) -> None:
    spec = _spec(settings)
    calendars = _list_item(spec, "/api/v1/calendars")
    books = _list_item(spec, "/api/v1/addressbooks")
    assert calendars["properties"]["source_type"] == books["properties"]["source_type"]
    assert "dav_url" in books["properties"]
    assert "resource_count" in books["properties"]


def test_calendar_detail_openapi_is_collection_out(settings: Settings) -> None:
    spec = _spec(settings)
    schema = spec["paths"]["/api/v1/calendars/{collection_id}"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    resolved = _resolve(spec, schema)
    assert _enum(spec, resolved["properties"]["source_type"]) == [
        "local",
        "external",
        "generated",
    ]
