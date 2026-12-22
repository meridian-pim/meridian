"""插件同步的安全快照差异计算，不执行数据库写入。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True, kw_only=True)
class SnapshotScope:
    """快照所属插件、用户、集合、数据流和源范围。"""

    plugin_id: str
    user_id: int
    collection_id: int
    stream: str
    source: str

    def __post_init__(self) -> None:
        """拒绝缺失或无效的范围标识。"""
        if any(
            not isinstance(value, str) or not value.strip()
            for value in (self.plugin_id, self.stream, self.source)
        ):
            raise ValueError("快照范围标识无效")
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
            for value in (self.user_id, self.collection_id)
        ):
            raise ValueError("快照范围用户或集合无效")


@dataclass(frozen=True, slots=True, kw_only=True)
class SnapshotPlan:
    """对账后应创建、更新和删除的 UID；不会执行写入。"""

    create: tuple[str, ...]
    update: tuple[str, ...]
    delete: tuple[str, ...]


def _ids(items: Iterable[str], uid_prefix: str) -> set[str]:
    ids: set[str] = set()
    for uid in items:
        if not isinstance(uid, str) or not uid.startswith(uid_prefix) or uid == uid_prefix:
            raise ValueError("快照 UID 不属于指定命名空间")
        if uid in ids:
            raise ValueError("快照包含重复 UID")
        ids.add(uid)
    return ids


def plan_snapshot(
    source_ids: Iterable[str],
    existing_ids: Iterable[str],
    *,
    source_scope: SnapshotScope,
    existing_scope: SnapshotScope,
    uid_prefix: str,
    mode: Literal["full", "incremental"],
    complete: bool,
    empty_source: Literal["reject", "allow"] = "reject",
    max_delete_count: int = 100,
    max_delete_fraction: float = 0.5,
) -> SnapshotPlan:
    """验证快照和删除限额，计算 UID 差异；调用方负责事务及来源完整性。

    ``full`` 仅接受调用方已验证完整性的源；``incremental`` 从不删除。
    默认不接受空完整源，且删除数量、占现有记录比例均受限。失败时不返回计划。
    范围必须从本次源及现有记录各自的可信元数据构造，不能仅复制同一个值。
    """
    if not isinstance(source_scope, SnapshotScope) or source_scope != existing_scope:
        raise ValueError("快照来源范围与现有记录范围不匹配")
    if not isinstance(uid_prefix, str) or not uid_prefix.strip():
        raise ValueError("快照 UID 前缀无效")
    if mode not in ("full", "incremental") or not isinstance(complete, bool):
        raise ValueError("快照模式或完整性标记无效")
    if empty_source not in ("reject", "allow"):
        raise ValueError("空源策略无效")
    if (
        isinstance(max_delete_count, bool)
        or not isinstance(max_delete_count, int)
        or max_delete_count < 0
    ):
        raise ValueError("删除数量上限无效")
    if (
        isinstance(max_delete_fraction, bool)
        or not isinstance(max_delete_fraction, (int, float))
        or not math.isfinite(max_delete_fraction)
        or not 0 <= max_delete_fraction <= 1
    ):
        raise ValueError("删除比例上限无效")
    if mode == "full" and not complete:
        raise ValueError("完整对账要求已验证的完整快照")

    source = _ids(source_ids, uid_prefix)
    existing = _ids(existing_ids, uid_prefix)
    if mode == "full" and not source and empty_source == "reject":
        raise ValueError("空快照需要明确允许")

    deleted = existing - source if mode == "full" else set()
    if len(deleted) > max_delete_count or (
        existing and len(deleted) / len(existing) > max_delete_fraction
    ):
        raise ValueError("快照删除量超过安全限额")
    return SnapshotPlan(
        create=tuple(sorted(source - existing)),
        update=tuple(sorted(source & existing)),
        delete=tuple(sorted(deleted)),
    )
