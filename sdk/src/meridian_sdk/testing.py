"""使用标准库为单个入口提供精确的功能替身。"""

from collections.abc import Mapping
from typing import cast
from unittest.mock import create_autospec

from meridian_sdk import Connection, UserContext


def user_context(
    *,
    settings: Mapping[str, object] | None = None,
    connections: Mapping[str, Connection] | None = None,
) -> UserContext:
    """未指定返回值的宿主操作默认报错，避免误把测试替身当作真实宿主。"""
    sample = UserContext(lambda _: None, {}, {})
    ctx = create_autospec(sample, spec_set=True)
    ctx.settings = dict(settings or {})
    ctx.connections = dict(connections or {})
    for name in (
        "get",
        "set",
        "delete",
        "occurrences",
        "import_task",
        "import_event",
        "delete_imported",
        "rename_imported",
    ):
        getattr(ctx, name).side_effect = AssertionError(f"请为 {name} 提供预期行为")
    return cast(UserContext, ctx)
