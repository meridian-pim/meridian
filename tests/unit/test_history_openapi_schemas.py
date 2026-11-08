"""历史 / 回收站 / 导入 / 标签 / 搜索 / Highlights 的 OpenAPI 组件形状。"""

from __future__ import annotations

from typing import Any

import pytest

from meridian.main import create_app

pytestmark = pytest.mark.unit


def _spec() -> dict[str, Any]:
    return create_app().openapi()


def _schema_ref(spec: dict[str, Any], path: str, method: str, status: str = "200") -> str:
    content = spec["paths"][path][method]["responses"][status]["content"]
    schema = content["application/json"]["schema"]
    ref = schema.get("$ref")
    assert isinstance(ref, str), schema
    return ref.rsplit("/", 1)[-1]


def _resolve(spec: dict[str, Any], name: str) -> dict[str, Any]:
    schema = spec["components"]["schemas"][name]
    assert isinstance(schema, dict)
    return schema


def _properties(schema: dict[str, Any]) -> dict[str, Any]:
    props = schema.get("properties")
    assert isinstance(props, dict) and props
    return props


def _deref(spec: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    if isinstance(ref, str):
        return _resolve(spec, ref.rsplit("/", 1)[-1])
    return node


def _enum(spec: dict[str, Any], node: dict[str, Any]) -> list[Any]:
    resolved = _deref(spec, node)
    values = resolved.get("enum")
    assert isinstance(values, list) and values, resolved
    return values


def test_history_and_misc_openapi_use_named_components() -> None:
    spec = _spec()
    schemas = spec["components"]["schemas"]

    trash_ref = _schema_ref(spec, "/api/v1/trash", "get")
    trash_page = _resolve(spec, trash_ref)
    trash_items = _properties(trash_page)["items"]
    trash_item_ref = trash_items["items"]["$ref"].rsplit("/", 1)[-1]
    trash_entry = _properties(_resolve(spec, trash_item_ref))
    assert trash_item_ref == "TrashEntryOut"
    assert set(trash_entry) >= {
        "id",
        "type",
        "title",
        "uid",
        "href",
        "collection_id",
        "deleted_at",
        "etag",
    }
    # journal / other 是必须的：回收站不过滤类型时会列出 VJOURNAL 等 Meridian
    # 没有视图的组件，少了这两档整页会 500（见 test_trash_entry_kind.py）。
    assert _enum(spec, trash_entry["type"]) == [
        "event",
        "task",
        "contact",
        "journal",
        "other",
    ]

    history_ref = _schema_ref(spec, "/api/v1/history/{kind}/{resource_id}", "get")
    history_page = _resolve(spec, history_ref)
    history_items = _properties(history_page)["items"]
    history_item_ref = history_items["items"]["$ref"].rsplit("/", 1)[-1]
    history_entry = _properties(_resolve(spec, history_item_ref))
    assert history_item_ref == "HistoryVersionOut"
    assert "parsed" not in history_entry
    assert "diff" not in history_entry
    assert _enum(spec, history_entry["change_type"]) == ["create", "update", "delete", "restore"]
    assert set(_enum(spec, history_entry["source"])) == {
        "dav",
        "compat",
        "rest",
        "mcp",
        "sync",
        "job",
        "import",
    }

    detail_ref = _schema_ref(spec, "/api/v1/history/{kind}/{resource_id}/{version_no}", "get")
    detail = _properties(_resolve(spec, detail_ref))
    assert detail_ref == "HistoryVersionDetailOut"
    assert "parsed" in detail
    assert "diff" in detail
    hunk_ref = detail["diff"]["items"]["$ref"].rsplit("/", 1)[-1]
    assert set(_properties(_resolve(spec, hunk_ref))) == {"path", "old", "new"}

    restore_ref = _schema_ref(
        spec, "/api/v1/history/{kind}/{resource_id}/{version_no}/restore", "post"
    )
    assert restore_ref == "ResourceAckOut"
    assert set(_properties(_resolve(spec, restore_ref))) == {"id", "href", "etag", "uid"}

    import_ref = _schema_ref(spec, "/api/v1/import", "post")
    assert import_ref == "ImportResultOut"
    assert set(_properties(_resolve(spec, import_ref))) == {
        "collection_id",
        "created",
        "skipped",
        "overwritten",
        "duplicated",
        "failed",
        "errors",
        "truncated",
    }

    calendar_export = spec["paths"]["/api/v1/export/calendars/{collection_id}"]["get"]
    calendar_content = calendar_export["responses"]["200"]["content"]
    assert "text/calendar" in calendar_content
    assert calendar_content["text/calendar"]["schema"]["format"] == "binary"
    assert "application/json" not in calendar_content

    vcard_export = spec["paths"]["/api/v1/export/addressbooks/{collection_id}"]["get"]
    vcard_content = vcard_export["responses"]["200"]["content"]
    assert "text/vcard" in vcard_content
    assert vcard_content["text/vcard"]["schema"]["format"] == "binary"
    assert "application/json" not in vcard_content

    tags_ref = _schema_ref(spec, "/api/v1/tags", "get")
    tags_page = _resolve(spec, tags_ref)
    tag_item_ref = _properties(tags_page)["items"]["items"]["$ref"].rsplit("/", 1)[-1]
    assert tag_item_ref == "TagOut"
    tag_out = _properties(_resolve(spec, tag_item_ref))
    counts_ref = tag_out["counts"]["$ref"].rsplit("/", 1)[-1]
    assert set(_properties(_resolve(spec, counts_ref))) == {"event", "task", "contact"}
    assert _schema_ref(spec, "/api/v1/tags/{name}", "patch") == "TagOut"
    assert _schema_ref(spec, "/api/v1/tags/{name}", "patch", "202") == "TagOperationOut"
    assert _schema_ref(spec, "/api/v1/tags/{name}", "delete", "202") == "TagOperationOut"
    op_out = _properties(_resolve(spec, "TagOperationOut"))
    assert set(op_out) == {"id", "state", "processed", "total", "error"}
    assert _schema_ref(spec, "/api/v1/tags/operations/{operation_id}", "get") == "TagOperationOut"

    search_ref = _schema_ref(spec, "/api/v1/search", "get")
    assert search_ref == "SearchOut"
    search_out = _properties(_resolve(spec, search_ref))
    assert set(search_out) >= {
        "events",
        "tasks",
        "contacts",
        "time_records",
        "items",
        "plugin_hits",
        "next_cursor",
    }
    hit_ref = search_out["items"]["items"]["$ref"].rsplit("/", 1)[-1]
    hit = _properties(_resolve(spec, hit_ref))
    assert _enum(spec, hit["kind"]) == ["event", "task", "contact", "time_record"]
    assert set(hit) >= {"overlay", "overlay_hidden", "id"}
    extra_ref = hit["extra"]["$ref"].rsplit("/", 1)[-1]
    extra = _properties(_resolve(spec, extra_ref))
    assert set(extra) >= {"status", "priority", "source_type"}
    assert _enum(spec, extra["source_type"]) == ["local", "external", "generated"]
    plugin_hit_ref = search_out["plugin_hits"]["items"]["$ref"].rsplit("/", 1)[-1]
    assert plugin_hit_ref == "PluginSearchHitOut"
    plugin_hit = _properties(_resolve(spec, plugin_hit_ref))
    assert set(plugin_hit) >= {"plugin_id", "kind", "id", "title"}
    assert _schema_ref(spec, "/api/v1/search/kinds", "get") == "SearchKindsOut"

    highlights_ref = _schema_ref(spec, "/api/v1/highlights", "get")
    highlights_page = _resolve(spec, highlights_ref)
    highlight_item_ref = _properties(highlights_page)["items"]["items"]["$ref"].rsplit("/", 1)[-1]
    assert highlight_item_ref == "HighlightOccurrenceOut"
    highlight = _properties(_resolve(spec, highlight_item_ref))
    assert set(highlight) >= {
        "resource_id",
        "collection_id",
        "recurrence_id",
        "instance_start",
        "instance_end",
        "tags",
    }

    assert "TrashEntryOut" in schemas
    assert "HistoryVersionOut" in schemas
    assert "HistoryVersionDetailOut" in schemas
    assert "ImportResultOut" in schemas
    assert "HighlightOccurrenceOut" in schemas
    assert "AuthSessionOut" in schemas
    assert "UserOut" in schemas
