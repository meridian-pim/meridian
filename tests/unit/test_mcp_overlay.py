"""MCP overlay 适配：令牌视图、tools/list 过滤、只读提示。不连库。"""

from __future__ import annotations

from contextvars import Token
from dataclasses import replace
from types import SimpleNamespace

import pytest

from meridian.core.errors import ReadOnlyCollectionError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.write import assert_overlay_allowed
from meridian.domain.resources.schemas import WriteMeta
from meridian.mcp.auth import (
    OVERLAY_TOOLS,
    WRITE_TOOLS,
    filter_hidden_overlay_tools,
    overlay_tools_exposed,
)
from meridian.mcp.context import (
    McpPrincipal,
    apply_overlay_view,
    mcp_write_meta,
    reset_request_context,
    set_request_context,
)
from meridian.mcp.errors import (
    READ_ONLY_HINT_ORIGINAL,
    READ_ONLY_HINT_OVERLAY,
    read_only_hint,
    unknown_tool_result,
)
from meridian.mcp.serialize import calendar_summary, occurrence_summary

pytestmark = pytest.mark.unit


def _principal(*, show_original: bool) -> McpPrincipal:
    return McpPrincipal(
        user_id=1,
        token_id=2,
        username="ada",
        tzid="Asia/Shanghai",
        week_start=1,
        label="test",
        client_ip=None,
        user_agent=None,
        show_original=show_original,
    )


def _bind(
    *, show_original: bool, overlay_tools_enabled: bool = True
) -> tuple[Token[McpPrincipal | None], Token[RuntimeSettings | None]]:
    runtime = RuntimeSettings.defaults()
    runtime = replace(
        runtime, mcp=replace(runtime.mcp, overlay_tools_enabled=overlay_tools_enabled)
    )
    return set_request_context(_principal(show_original=show_original), runtime)


def test_write_meta_defaults_overlay_writes() -> None:
    assert WriteMeta().overlay_writes is True
    assert WriteMeta(overlay_writes=False).overlay_writes is False


def test_assert_overlay_allowed_blocks_original_view() -> None:
    collections = CollectionService()
    row = SimpleNamespace(id=9, source_type="external")
    assert_overlay_allowed(collections, row, WriteMeta())  # type: ignore[arg-type]
    with pytest.raises(ReadOnlyCollectionError):
        assert_overlay_allowed(collections, row, WriteMeta(overlay_writes=False))  # type: ignore[arg-type]


def test_calendar_summary_writable_follows_overlay_view() -> None:
    row = SimpleNamespace(
        id=3,
        slug="school",
        name="School",
        description=None,
        color=None,
        source_type="external",
        is_writable=False,
        supported_components=["VEVENT"],
    )
    original = calendar_summary(row, overlay_view=False)
    overlay = calendar_summary(row, overlay_view=True)
    assert original["writable"] is False
    assert overlay["writable"] is True


def test_occurrence_summary_omits_overlay_on_original_view() -> None:
    row = SimpleNamespace(
        resource_id=11,
        collection_id=3,
        recurrence_id=None,
        instance_start=None,
        instance_end=None,
        overlay="patch",
        overlay_hidden=False,
        view_etag='"view"',
        etag='"raw"',
        uid="evt-1",
    )
    original = occurrence_summary(row, "Asia/Shanghai", include_overlay=False)
    overlay = occurrence_summary(row, "Asia/Shanghai", include_overlay=True)
    assert "overlay" not in original
    assert "overlay_hidden" not in original
    assert original.get("etag") == '"raw"'
    assert overlay["overlay"] == "patch"
    assert overlay["overlay_hidden"] is False
    assert overlay["etag"] == '"view"'


def test_read_only_hint_follows_principal() -> None:
    tokens = _bind(show_original=True)
    try:
        assert READ_ONLY_HINT_ORIGINAL in read_only_hint()
        assert apply_overlay_view() is False
        assert mcp_write_meta().overlay_writes is False
    finally:
        reset_request_context(*tokens)
    tokens = _bind(show_original=False)
    try:
        assert READ_ONLY_HINT_OVERLAY in read_only_hint()
        assert apply_overlay_view() is True
        assert mcp_write_meta().overlay_writes is True
    finally:
        reset_request_context(*tokens)


def test_overlay_tools_exposed_and_write_set() -> None:
    runtime_on = RuntimeSettings.defaults()
    runtime_off = SimpleNamespace(
        mcp=SimpleNamespace(overlay_tools_enabled=False, write_enabled=True)
    )
    overlay_principal = _principal(show_original=False)
    original_principal = _principal(show_original=True)
    assert overlay_tools_exposed(overlay_principal, runtime_on) is True
    assert overlay_tools_exposed(original_principal, runtime_on) is False
    assert overlay_tools_exposed(overlay_principal, runtime_off) is False
    assert "overlay_upsert" in WRITE_TOOLS
    assert "overlay_clear" in WRITE_TOOLS
    assert "overlay_status" not in WRITE_TOOLS
    assert {
        "overlay_status",
        "overlay_search_original",
        "overlay_upsert",
        "overlay_clear",
    } == OVERLAY_TOOLS


def test_filter_hidden_overlay_tools_from_list_dict() -> None:
    result = {
        "tools": [
            {"name": "event_search"},
            {"name": "overlay_status"},
            {"name": "overlay_upsert"},
            {"name": "calendar_list"},
        ]
    }
    filtered = filter_hidden_overlay_tools(result)
    assert isinstance(filtered, dict)
    names = [item["name"] for item in filtered["tools"]]
    assert names == ["event_search", "calendar_list"]


def test_unknown_tool_result_matches_sdk_text() -> None:
    payload = unknown_tool_result("overlay_status")
    assert payload.is_error is True
    texts = [
        text for item in payload.content if isinstance(text := getattr(item, "text", None), str)
    ]
    assert texts == ["Unknown tool: overlay_status"]
