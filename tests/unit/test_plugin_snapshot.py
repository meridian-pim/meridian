"""插件安全快照差异计算。"""

from collections.abc import Iterable
from dataclasses import replace
from typing import Any

import pytest

from meridian.plugins.snapshot import SnapshotPlan, SnapshotScope, plan_snapshot

_SCOPE = SnapshotScope(plugin_id="sample", user_id=1, collection_id=2, stream="tasks", source="all")


def _plan(source: Iterable[str], existing: Iterable[str], **kwargs: Any) -> SnapshotPlan:
    params: dict[str, Any] = {
        "source_scope": _SCOPE,
        "existing_scope": _SCOPE,
        "uid_prefix": "sample-task-",
        "mode": "full",
        "complete": True,
    }
    params.update(kwargs)
    return plan_snapshot(source, existing, **params)


def test_complete_snapshot_returns_disjoint_deterministic_plan() -> None:
    plan = _plan(["sample-task-c", "sample-task-b"], ["sample-task-a", "sample-task-b"])
    assert plan.create == ("sample-task-c",)
    assert plan.update == ("sample-task-b",)
    assert plan.delete == ("sample-task-a",)


def test_incremental_never_deletes_even_if_empty_and_incomplete() -> None:
    plan = _plan([], ["sample-task-a"], mode="incremental", complete=False)
    assert plan.create == plan.update == plan.delete == ()
    plan = _plan(["sample-task-b"], ["sample-task-a"], mode="incremental", complete=False)
    assert plan.create == ("sample-task-b",) and plan.delete == ()


def test_full_snapshot_requires_complete_and_explicit_empty_policy() -> None:
    with pytest.raises(ValueError, match="完整"):
        _plan(["sample-task-a"], ["sample-task-a"], complete=False)
    with pytest.raises(ValueError, match="空快照"):
        _plan([], ["sample-task-a"])
    with pytest.raises(ValueError, match="限额"):
        _plan([], ["sample-task-a"], empty_source="allow")
    plan = _plan([], ["sample-task-a"], empty_source="allow", max_delete_fraction=1)
    assert plan.delete == ("sample-task-a",)


@pytest.mark.parametrize("side", ["source", "existing"])
def test_duplicate_ids_are_rejected_before_plan(side: str) -> None:
    duplicated = iter(["sample-task-a", "sample-task-a"])
    with pytest.raises(ValueError, match="重复"):
        _plan(duplicated if side == "source" else [], duplicated if side == "existing" else [])


@pytest.mark.parametrize("side", ["source", "existing"])
def test_ids_outside_namespace_are_rejected_without_echo(side: str) -> None:
    with pytest.raises(ValueError, match="命名空间") as exc:
        _plan(
            ["private-uid"] if side == "source" else [],
            ["private-uid"] if side == "existing" else [],
        )
    assert "private-uid" not in str(exc.value)


@pytest.mark.parametrize(
    "change",
    [
        {"plugin_id": "other"},
        {"user_id": 9},
        {"collection_id": 9},
        {"stream": "lessons"},
        {"source": "different-window"},
    ],
)
def test_mismatched_scope_rejected_even_in_incremental_mode(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="范围"):
        _plan(["sample-task-a"], [], existing_scope=replace(_SCOPE, **change), mode="incremental")


def test_deletion_count_and_fraction_guard_independently() -> None:
    source = ["sample-task-a", "sample-task-b"]
    existing = [*source, "sample-task-c", "sample-task-d"]
    with pytest.raises(ValueError, match="限额"):
        _plan(source, existing, max_delete_count=1, max_delete_fraction=1)
    with pytest.raises(ValueError, match="限额"):
        _plan(source, existing, max_delete_count=2, max_delete_fraction=0.49)
    assert len(_plan(source, existing, max_delete_count=2, max_delete_fraction=0.5).delete) == 2


@pytest.mark.parametrize(
    "option",
    [
        {"mode": "typo"},
        {"complete": 1},
        {"empty_source": "typo"},
        {"max_delete_count": -1},
        {"max_delete_count": True},
        {"max_delete_fraction": float("nan")},
        {"max_delete_fraction": 1.1},
        {"uid_prefix": ""},
    ],
)
def test_invalid_configuration_fails_closed(option: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        _plan(["sample-task-a"], [], **option)


def test_fraction_at_decimal_limit_is_allowed() -> None:
    existing = [f"sample-task-{index}" for index in range(100)]
    assert len(_plan(existing[29:], existing, max_delete_fraction=0.29).delete) == 29
    with pytest.raises(ValueError, match="安全限额"):
        _plan(existing[30:], existing, max_delete_fraction=0.29)
