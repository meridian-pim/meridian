"""两套真实 venv 和 PostgreSQL 上的隔离验证。"""

import asyncio
import sys
import uuid
import venv
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.operations import PluginUserOperations
from meridian.plugins.sdk import PluginUserContext
from meridian.plugins.worker import invoke

pytestmark = pytest.mark.integration

_PROBE = """
import json, os, sys, time
from importlib.metadata import version
import sample_dependency
assert "APP_SECRET" not in os.environ and "DATABASE_URL" not in os.environ
assert version("sample_dependency") == sample_dependency.VERSION
op = json.loads(input())["mode"]
print(json.dumps({"version": sample_dependency.VERSION}))
input()
if op == "exit":
    os._exit(11)
if op == "hang":
    time.sleep(20)
print(json.dumps({"result": {"ok": 1}}))
"""


def make_env(root: Path) -> Path:
    """使用标准库构造不继承宿主包的插件环境。"""
    venv.create(root / ".venv", with_pip=False, symlinks=True)
    return root / f".venv/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"


@pytest.fixture
def workers(tmp_path: Path) -> Iterator[Path]:
    for name, version in (("school", "1.0"), ("other", "2.0")):
        root = tmp_path / name
        site = make_env(root)
        (root / "__init__.py").write_text("def register(ctx): pass")
        (site / "sample_dependency.py").write_text(f"VERSION = {version!r}")
        meta = site / f"sample_dependency-{version}.dist-info"
        meta.mkdir()
        (meta / "METADATA").write_text(f"Name: sample_dependency\nVersion: {version}\n")
        (site / "meridian_sdk.py").write_text(_PROBE)
    load_plugins(in_tree_root=tmp_path)
    yield tmp_path
    reset_loaded_plugins()


async def test_versions(workers: Path) -> None:
    seen: list[str] = []

    async def receive(data: dict[str, Any]) -> None:
        seen.append(data["version"])

    await asyncio.gather(
        *(invoke(workers / name, {"mode": "ok"}, receive) for name in ("school", "other"))
    )
    assert sorted(seen) == ["1.0", "2.0"]


async def test_recovery(
    workers: Path, db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    row = User(username=uuid.uuid4().hex, display_name="worker", password_hash="unused")
    db_session.add(row)
    await db_session.flush()
    user = PluginUserContext(plugin_id="school", user_id=row.id)
    ops = PluginUserOperations(user)

    async def receive(data: dict[str, Any]) -> None:
        if await ops.storage.get(db_session, "remote_1") is None:
            await ops.storage.set(db_session, "remote_1", data["version"])
            await ops.storage.set(
                db_session, "count", 1 + await ops.storage.get(db_session, "count", 0)
            )

    async def sync(
        session: AsyncSession, ctx: PluginUserContext, runtime: RuntimeSettings
    ) -> dict[str, int]:
        return await invoke(workers / "school", {"mode": mode}, receive, deadline_seconds=1.5)

    for mode in ("exit", "hang", "ok", "ok"):
        result = await ops.run_sync(db_session, runtime_settings, sync)
        assert (result.error_code is None) == (mode == "ok")
        assert await ops.storage.get(db_session, "count", 0) == int(mode == "ok")

    await db_session.commit()
    assert db_session.bind

    async def revoke(data: dict[str, Any]) -> None:
        await ops.storage.set(db_session, "pending", data["version"])
        async with AsyncSession(db_session.bind) as other, other.begin():
            await PluginSettingsService().set_user_enabled(
                other, "school", user.user_id, enabled=False
            )

    async def revoked_sync(
        session: AsyncSession, ctx: PluginUserContext, runtime: RuntimeSettings
    ) -> dict[str, int]:
        return await invoke(workers / "school", {"mode": "ok"}, revoke)

    with pytest.raises(NotFoundError):
        await ops.run_sync(db_session, runtime_settings, revoked_sync)
    assert (
        await PluginStorageService("school").get_user(db_session, user.user_id, "pending") is None
    )
