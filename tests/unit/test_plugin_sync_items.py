"""插件同步数据项 SDK 的登记与用户级读取。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.plugins.context import clear_plugin_enabled_cache
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.sync_items import read_sync_item, registered_sync_items

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset_plugin_state() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()


def _write_plugin(root: Path, plugin_id: str, code: str) -> None:
    plugin_path = root / plugin_id
    plugin_path.mkdir()
    (plugin_path / "__init__.py").write_text(code, encoding="utf-8")


def test_plugin_can_register_multiple_namespaced_sync_items(tmp_path: Path) -> None:
    _write_plugin(
        tmp_path,
        "study",
        """\
from meridian.plugins.context import PluginContext

async def _read(_context):
    return {"title": "本周安排"}

def register(ctx: PluginContext):
    ctx.register_sync_item("schedule", title="学习安排", description="本周计划", reader=_read)
    ctx.register_sync_item("progress", title="学习进度", description="完成度", reader=_read)
""",
    )

    load_plugins(in_tree_root=tmp_path)

    registrations = registered_sync_items()
    assert [item.id for item in registrations] == [
        "plugin_study_progress",
        "plugin_study_schedule",
    ]
    assert all(item.owner_plugin_id == "study" for item in registrations)


def test_sync_item_rejects_live_kind_from_another_plugin(tmp_path: Path) -> None:
    _write_plugin(
        tmp_path,
        "study",
        """\
from meridian.plugins.context import PluginContext

def register(ctx: PluginContext):
    async def _read(_context):
        return {}

    ctx.register_sync_item(
        "schedule",
        title="学习安排",
        description="本周计划",
        reader=_read,
        live_kinds=("plugin_other_changed",),
    )
""",
    )

    with pytest.raises(PluginLoadError, match="plugin_study_<name>"):
        load_plugins(in_tree_root=tmp_path)


@pytest.mark.asyncio
async def test_sync_item_reader_receives_the_authenticated_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(
        tmp_path,
        "study",
        """\
from meridian.plugins.context import PluginContext

async def _read(context):
    return {"user_id": context.user.user_id}

def register(ctx: PluginContext):
    ctx.register_sync_item("schedule", title="学习安排", description="本周计划", reader=_read)
""",
    )
    load_plugins(in_tree_root=tmp_path)

    is_enabled = AsyncMock(return_value=True)
    monkeypatch.setattr(PluginSettingsService, "is_user_enabled", is_enabled)
    session = object()
    result = await read_sync_item(
        "plugin_study_schedule",
        session=session,  # type: ignore[arg-type]
        user_id=42,
        runtime=RuntimeSettings.defaults(),
    )

    assert result == {"user_id": 42}
    is_enabled.assert_awaited_once_with(session, "study", 42)
    is_enabled.return_value = False
    with pytest.raises(KeyError, match="plugin_study_schedule"):
        await read_sync_item(
            "plugin_study_schedule",
            session=session,  # type: ignore[arg-type]
            user_id=42,
            runtime=RuntimeSettings.defaults(),
        )
