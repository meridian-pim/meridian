"""插件宿主 SDK：slug 与只读门面，不连库。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError, ReadOnlyCollectionError
from meridian.core.ids import is_valid_slug
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.service import EventService
from meridian.plugins.context import PluginContext
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.sdk import (
    PluginCollections,
    PluginEvents,
    PluginHost,
    PluginOccurrenceView,
    PluginTasks,
    _plugin_occurrence_views,
    plugin_collection_slug,
)

pytestmark = pytest.mark.unit


def test_plugin_collection_slug_hyphenates_underscore() -> None:
    slug = plugin_collection_slug("my_plugin", "Hello World")
    assert slug == "plugin-my-plugin-hello-world"
    assert is_valid_slug(slug)


def test_plugin_collection_slug_truncates() -> None:
    slug = plugin_collection_slug("demo", "x" * 80)
    assert len(slug) <= 64
    assert slug.startswith("plugin-demo-")
    assert is_valid_slug(slug)


def test_require_writable_rejects_generated() -> None:
    cols = PluginCollections("demo", RuntimeSettings.defaults())
    with pytest.raises(ReadOnlyCollectionError):
        cols.require_writable(SimpleNamespace(id=1, source_type="generated"))  # type: ignore[arg-type]
    cols.require_writable(SimpleNamespace(id=2, source_type="local"))  # type: ignore[arg-type]


def test_context_host_is_per_call(runtime_settings: RuntimeSettings) -> None:
    ctx = PluginContext(
        PluginInfo(id="demo", name="Demo", version="0", origin="in-tree", path=Path())
    )
    first = ctx.host(runtime_settings)
    second = ctx.host(runtime_settings)
    assert isinstance(first, PluginHost)
    assert first is not second
    assert first.plugin_id == "demo"
    assert isinstance(first.tasks, PluginTasks)
    assert first.tasks is not second.tasks


def test_plugin_occurrence_view_preserves_overlay_and_all_day_fields() -> None:
    """SDK 输出保留覆盖后数据和隐藏标记，不暴露资源原文。"""
    start = datetime(2026, 11, 10, 0, tzinfo=UTC)
    row = SimpleNamespace(
        resource_id=12,
        uid="event-uid",
        collection_id=5,
        recurrence_id=None,
        instance_start=start,
        instance_end=start + timedelta(days=1),
        summary="覆盖后的标题",
        due_utc=None,
        is_all_day=True,
        overlay="patch",
        overlay_hidden=False,
        status="CONFIRMED",
        priority=None,
        percent_complete=None,
        raw_data="must not escape",
    )

    view = _plugin_occurrence_views([row])[0]

    assert isinstance(view, PluginOccurrenceView)
    assert view.summary == "覆盖后的标题"
    assert view.overlay == "patch"
    assert view.overlay_hidden is False
    assert view.is_all_day is True
    assert not hasattr(view, "raw_data")


async def test_plugin_event_listing_scopes_collection_ownership_to_user(
    runtime_settings: RuntimeSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """插件事件读取按 Token 用户检查集合归属，并保序去重集合 ID。"""
    ownership_checks: list[tuple[int, int]] = []
    forwarded: list[tuple[int, list[int]]] = []

    async def get_owned(session: AsyncSession, user_id: int, collection_id: int) -> SimpleNamespace:
        del session
        ownership_checks.append((user_id, collection_id))
        if collection_id == 7:
            raise NotFoundError("集合不存在")
        return SimpleNamespace(type="calendar")

    async def list_views(
        self: EventService,
        session: object,
        user_id: int,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        component_type: str | None = None,
        default_tzid: str,
        include_cancelled: bool = False,
        apply_overlay: bool = True,
    ) -> list[SimpleNamespace]:
        del self, session, start, end, component_type, default_tzid, include_cancelled
        assert apply_overlay is True
        forwarded.append((user_id, collection_ids))
        return []

    monkeypatch.setattr(EventService, "list_occurrence_views", list_views)
    events = PluginEvents(runtime_settings)
    monkeypatch.setattr(events._collections, "get_owned", get_owned)
    start = datetime(2026, 11, 10, tzinfo=UTC)
    end = start + timedelta(days=1)

    async with AsyncSession() as session:
        assert (
            await events.list_occurrence_views(session, 41, [5, 5], start, end, default_tzid="UTC")
            == []
        )
        with pytest.raises(NotFoundError):
            await events.list_occurrence_views(session, 42, [7], start, end, default_tzid="UTC")
    assert ownership_checks == [(41, 5), (42, 7)]
    assert forwarded == [(41, [5])]


def _probe_context() -> PluginContext:
    return PluginContext(
        PluginInfo(id="probe", name="Probe", version="0.1.0", origin="in-tree", path=Path())
    )


def test_register_user_setting_collection_without_kind_fails() -> None:
    ctx = _probe_context()
    with pytest.raises(PluginLoadError):
        ctx.register_user_setting(
            SettingDescriptor(
                key="target",
                type=SettingType.COLLECTION,
                default=0,
                description="目标集合",
            )
        )


def test_register_user_setting_int_with_collection_kind_fails() -> None:
    ctx = _probe_context()
    with pytest.raises(PluginLoadError):
        ctx.register_user_setting(
            SettingDescriptor(
                key="target",
                type=SettingType.INT,
                default=0,
                description="目标集合",
                collection_kind="calendar",
            )
        )


def test_register_user_setting_collection_with_kind_ok() -> None:
    ctx = _probe_context()
    ctx.register_user_setting(
        SettingDescriptor(
            key="target",
            type=SettingType.COLLECTION,
            default=0,
            description="目标集合",
            collection_kind="calendar",
        )
    )
    assert len(ctx.user_settings) == 1
    assert ctx.user_settings[0].collection_kind == "calendar"


def _write_plugin(root: Path, plugin_id: str, code: str) -> None:
    plugin_dir = root / plugin_id
    plugin_dir.mkdir()
    (plugin_dir / "__init__.py").write_text(code, encoding="utf-8")


def test_register_user_setting_visible_when_requires_both_fields() -> None:
    ctx = _probe_context()
    with pytest.raises(PluginLoadError, match="visible_when"):
        ctx.register_user_setting(
            SettingDescriptor(
                key="flag",
                type=SettingType.BOOL,
                default=True,
                description="flag",
                visible_when_key="other",
            )
        )
    with pytest.raises(PluginLoadError, match="visible_when"):
        ctx.register_user_setting(
            SettingDescriptor(
                key="flag",
                type=SettingType.BOOL,
                default=True,
                description="flag",
                visible_when_equals=True,
            )
        )


def test_register_user_setting_visible_when_rejects_non_scalar() -> None:
    ctx = _probe_context()
    with pytest.raises(PluginLoadError, match="visible_when_equals"):
        ctx.register_user_setting(
            SettingDescriptor(
                key="flag",
                type=SettingType.BOOL,
                default=True,
                description="flag",
                visible_when_key="other",
                visible_when_equals=["x"],  # type: ignore[arg-type]
            )
        )


def test_load_plugin_rejects_visible_when_missing_controller(tmp_path: Path) -> None:
    reset_loaded_plugins()
    code = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def register(ctx: PluginContext) -> None:
    ctx.register_user_setting(
        SettingDescriptor(
            key="shown",
            type=SettingType.STR,
            default="",
            description="shown",
            visible_when_key="missing",
            visible_when_equals=True,
        )
    )
"""
    _write_plugin(tmp_path, "probe", code)
    with pytest.raises(PluginLoadError, match="visible_when_key"):
        load_plugins(in_tree_root=tmp_path)


def test_load_plugin_accepts_visible_when_bool_controller(tmp_path: Path) -> None:
    reset_loaded_plugins()
    code = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def register(ctx: PluginContext) -> None:
    ctx.register_user_setting(
        SettingDescriptor(
            key="write_local",
            type=SettingType.BOOL,
            default=True,
            description="write local",
        )
    )
    ctx.register_user_setting(
        SettingDescriptor(
            key="calendar_id",
            type=SettingType.COLLECTION,
            default=0,
            description="calendar",
            collection_kind="calendar",
            visible_when_key="write_local",
            visible_when_equals=True,
        )
    )
"""
    _write_plugin(tmp_path, "probe", code)
    registry = load_plugins(in_tree_root=tmp_path)
    loaded = registry.get("probe")
    assert loaded is not None
    calendar = next(item for item in loaded.context.user_settings if item.key == "calendar_id")
    assert calendar.visible_when_key == "write_local"
    assert calendar.visible_when_equals is True
    reset_loaded_plugins()
