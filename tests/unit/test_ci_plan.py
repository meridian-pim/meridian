"""推送、PR、定时和手动 CI 的选择规则。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from scripts import ci_plan

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 26, 16, 27, tzinfo=UTC)
A, B, C = ("a" * 40, "b" * 40, "c" * 40)


def _push(
    ref: str = "main", before: str = A, after: str = B, timestamp: str = "2026-12-26T01:00:00Z"
) -> dict[str, str]:
    return {
        "timestamp": timestamp,
        "ref": f"refs/heads/{ref}",
        "before": before,
        "after": after,
        "activity_type": "push",
    }


def test_nightly_beijing_boundaries_and_no_activity() -> None:
    """延迟触发仍按自然日，排除当日零点和前两天的推送。"""
    assert ci_plan.nightly([], NOW) == []
    events = [
        _push("today", timestamp="2026-12-26T16:00:00Z"),
        _push("last", after=C, timestamp="2026-12-26T15:59:59Z"),
        _push("first", timestamp="2026-12-25T16:00:00Z"),
        _push("old", timestamp="2026-12-25T15:59:59Z"),
    ]
    assert ci_plan.nightly(events, NOW, lambda *_: True) == [B, C]
    assert ci_plan.nightly([events[0], events[-1]], NOW) == []


def test_nightly_whole_day_latest_distinct_live_heads() -> None:
    """最后一次只改文档也验证全日代码，跳过删除分支、标签和重复 SHA。"""
    events = [
        {**_push("gone"), "activity_type": "branch_deletion", "after": ci_plan.ZERO},
        {**_push(), "ref": "refs/tags/v1"},
        {**_push("dev", A, C), "activity_type": "pr_merge"},
        _push("main", B, C),
        _push("main"),
        _push("gone"),
    ]
    diffs: list[tuple[str, str]] = []

    def record(base: str, tip: str) -> bool:
        diffs.append((base, tip))
        return True

    assert ci_plan.nightly(events, NOW, record) == [C]
    assert set(diffs) == {(A, C)}
    assert ci_plan.nightly(events, NOW, lambda *_: False) == []


def test_docs_and_build_inputs() -> None:
    """普通说明可跳过，生产镜像和验证输入不能跳过。"""
    assert not ci_plan.needs_ci(["README.md", "docs/guide.md", ".agents/README.md"])
    for path in (
        "docs/release/license-text-sha256.json",
        "THIRD-PARTY-NOTICES.md",
        "frontend/package-lock.json",
        ".github/workflows/ci.yml",
        "Dockerfile",
    ):
        assert ci_plan.needs_ci(["README.md", path])


def test_dispatch_and_pr(monkeypatch: pytest.MonkeyPatch) -> None:
    """手动运行不过滤，PR 比较目标分支和待合并的提交。"""
    assert ci_plan.select_commits("workflow_dispatch", {}, C) == ([C], True)
    monkeypatch.setattr(
        ci_plan,
        "_changed_paths",
        lambda base, tip: ["src/core.py"] if (base, tip) == (A, C) else ["docs/setup.md"],
    )
    assert ci_plan.select_commits("pull_request", {"pull_request": {"base": {"sha": A}}}, C) == (
        [C],
        False,
    )
    assert ci_plan.select_commits("push", {"before": B}, C) == ([], False)
    monkeypatch.setattr(ci_plan, "_changed_paths", lambda *_: [".github/workflows/checks.yml"])
    assert ci_plan.select_commits("push", {"before": A}, C) == ([C], True)
    assert ci_plan.select_commits("pull_request", {"pull_request": {"base": {"sha": A}}}, C) == (
        [C],
        False,
    )


def test_explicit_full_push_requires_a_separate_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """仅推送末次提交的独立标记可显式复验完整矩阵，正文提及标记不触发。"""
    monkeypatch.setattr(ci_plan, "_changed_paths", lambda *_: ["src/app.py"])
    payload: dict[str, Any] = {
        "before": A,
        "head_commit": {"message": "fix: 修复兼容性\n\nCI: full"},
    }
    assert ci_plan.select_commits("push", payload, B) == ([B], True)
    payload["head_commit"] = {"message": "docs: 说明 CI: full 用法"}
    assert ci_plan.select_commits("push", payload, B) == ([B], False)
    payload["head_commit"] = None
    assert ci_plan.select_commits("push", payload, B) == ([B], False)
    payload["head_commit"] = {"message": "CI: full"}
    payload["pull_request"] = {"base": {"sha": A}}
    assert ci_plan.select_commits("pull_request", payload, B) == ([B], False)


def test_nightly_drops_deleted_tip_after_midnight() -> None:
    """调度前已删除的分支不再可用，当日新推送则留到下一晚。"""
    today = _push("temp", timestamp="2026-12-26T16:01:00Z")
    deleted = {**today, "activity_type": "branch_deletion", "after": ci_plan.ZERO}
    assert ci_plan.nightly([deleted, _push("temp")], NOW, lambda *_: True) == []
    assert ci_plan.nightly([today, _push("temp", after=C)], NOW, lambda *_: True) == [C]


def test_schedule_skips_completed_full_run_and_propagates_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """手动全量通过的提交无需重跑，GitHub 查询失败不能误判为无变化。"""
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setattr(ci_plan, "_run", lambda *args: '{"created_at":"2026-12-26T16:27:00Z"}')

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> FixedDateTime:
            return cls.fromtimestamp(NOW.timestamp(), tz=tz)

    monkeypatch.setattr(ci_plan, "datetime", FixedDateTime)
    monkeypatch.setattr(ci_plan, "nightly", lambda *_: [A, B])

    def pages(url: str) -> list[Any]:
        return (
            [[]]
            if "/activity?" in url
            else [{"workflow_runs": [{"head_sha": A, "created_at": "2026-12-26T15:00:00Z"}]}]
        )

    monkeypatch.setattr(ci_plan, "_pages", pages)
    assert ci_plan.select_commits("schedule", {}, C) == ([B], True)

    def fail(_: str) -> list[Any]:
        raise RuntimeError("activity unavailable")

    monkeypatch.setattr(ci_plan, "_pages", fail)
    with pytest.raises(RuntimeError, match="activity unavailable"):
        ci_plan.select_commits("schedule", {}, C)


def test_unknown_diff_push_runs_full_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_plan, "_changed_paths", lambda *_: None)
    assert ci_plan.select_commits("push", {"before": A}, B) == ([B], True)


def test_missing_tip_does_not_block_other_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_plan, "_object_exists", lambda obj: not obj.startswith(B))
    monkeypatch.setattr(ci_plan, "_run", lambda *args: "src/app.py\0")
    events = [_push("good", after=C), _push("gone", after=B)]
    assert ci_plan.nightly(events, NOW) == [C]


def test_readme_deletion_and_rename_keep_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_plan, "_changed_paths", lambda *_: ["README.md", "README.en.md"])
    monkeypatch.setattr(ci_plan, "_object_exists", lambda *_: False)
    assert ci_plan.select_commits("push", {"before": A}, B) == ([B], False)
    assert ci_plan.changed(A, B)
    monkeypatch.setattr(ci_plan, "_object_exists", lambda *_: True)
    assert ci_plan.select_commits("push", {"before": A}, B) == ([], False)


def test_schedule_uses_original_run_time_and_rejects_expired_activity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setattr(ci_plan, "_run", lambda *args: '{"created_at":"2026-12-26T16:27:00Z"}')
    monkeypatch.setattr(ci_plan, "_pages", lambda url: [[_push()]])
    captured: list[datetime] = []

    def capture(events: Any, now: datetime) -> list[str]:
        captured.append(now)
        return []

    monkeypatch.setattr(ci_plan, "nightly", capture)

    class RerunTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> RerunTime:
            return cls.fromtimestamp(datetime(2026, 12, 28, tzinfo=UTC).timestamp(), tz=tz)

    monkeypatch.setattr(ci_plan, "datetime", RerunTime)
    assert ci_plan.select_commits("schedule", {}, C) == ([], True)
    assert captured[0] == NOW.astimezone(ci_plan.BEIJING)

    class ExpiredTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> ExpiredTime:
            return cls.fromtimestamp(datetime(2027, 1, 10, tzinfo=UTC).timestamp(), tz=tz)

    monkeypatch.setattr(ci_plan, "datetime", ExpiredTime)
    with pytest.raises(RuntimeError, match="无法覆盖"):
        ci_plan.select_commits("schedule", {}, C)


def test_nightly_ignores_deletion_after_original_run() -> None:
    deletion = {
        **_push("temp", timestamp="2026-12-27T16:00:00Z"),
        "activity_type": "branch_deletion",
        "after": ci_plan.ZERO,
    }
    assert ci_plan.nightly([deletion, _push("temp")], NOW, lambda *_: True) == [B]
