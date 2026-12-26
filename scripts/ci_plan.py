"""选择 GitHub Actions 要验证的提交，按北京时间合并前一天的推送。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

BEIJING = ZoneInfo("Asia/Shanghai")
ZERO = "0" * 40


def _run(*args: str) -> str:
    return subprocess.check_output(args, text=True)  # noqa: S603 — 不通过 shell


def _sha(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", value) or value == ZERO:
        raise ValueError(f"无效的提交 SHA {value!r}")
    return value


def needs_ci(paths: Iterable[str]) -> bool:
    """仅跳过普通文档，保留镜像许可证、打包输入以及未知路径。"""
    return any(
        path.startswith("docs/release/")
        or path in {"THIRD-PARTY-NOTICES.md", "LICENSE", "NOTICE"}
        or not (
            path.startswith(("docs/", ".agents/")) or ("/" not in path and path.endswith(".md"))
        )
        for path in paths
        if path
    )


class MissingTarget(Exception):
    """目标提交已不可用，跳过该分支。"""


def _object_exists(name: str) -> bool:
    return (
        subprocess.run(  # noqa: S603
            ["git", "cat-file", "-e", name],  # noqa: S607
            check=False,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def _readme_removed(paths: list[str], after: str) -> bool:
    return "README.md" in paths and not _object_exists(f"{after}:README.md")


def _changed_paths(before: str, after: str) -> list[str] | None:
    """新分支与主线的共同祖先比较，强推后找不到旧对象时保守运行。"""
    _sha(after)
    if not _object_exists(f"{after}^{{commit}}"):
        raise MissingTarget(f"目标提交 {after} 不可用，跳过该分支")
    if not before or before == ZERO:
        try:
            base = _run("git", "merge-base", "origin/main", after).strip()
        except subprocess.CalledProcessError as error:
            if error.returncode != 1:
                raise
            return None  # 独立历史没有共同祖先。
        if base == after:
            return None
    else:
        base = _sha(before)
        if not _object_exists(f"{base}^{{commit}}"):
            return None
    return _run("git", "diff", "--no-renames", "--name-only", "-z", base, after).split("\0")


def changed(before: str, after: str) -> bool:
    """无法还原差异时保守运行。"""
    paths = _changed_paths(before, after)
    return paths is None or needs_ci(paths) or _readme_removed(paths, after)


def nightly(
    activity: Iterable[dict[str, Any]],
    now: datetime,
    has_changes: Callable[[str, str], bool] = changed,
) -> list[str]:
    """按事件时间选每个分支昨日最后的提交，覆盖整日差异并按 SHA 去重。"""
    yesterday = now.astimezone(BEIJING).date() - timedelta(days=1)
    bounds: dict[str, tuple[str, str]] = {}
    # API 返回最新在前。逆序处理，保留同一秒内 GitHub 的事件顺序。
    for item in reversed(list(activity)):
        timestamp = datetime.fromisoformat(item["timestamp"]).astimezone(BEIJING)
        if timestamp > now:
            continue
        day = timestamp.date()
        if day < yesterday:
            continue
        ref = item["ref"]
        if not ref.startswith("refs/heads/"):
            continue
        if item["activity_type"] == "branch_deletion":
            bounds.pop(ref, None)
            continue
        if day != yesterday:
            continue
        first = bounds[ref][0] if ref in bounds else item.get("before") or ZERO
        bounds[ref] = (first, _sha(item["after"]))
    commits = set()
    for base, tip in bounds.values():
        try:
            if has_changes(base, tip):
                commits.add(tip)
        except MissingTarget as error:
            print(str(error), file=sys.stderr)
    return sorted(commits)


def _pages(endpoint: str) -> list[Any]:
    # 请求失败直接让计划任务失败，不能把权限问题或限流误报成无变化。
    return list(json.loads(_run("gh", "api", "--paginate", "--slurp", endpoint)))


def select_commits(event: str, payload: dict[str, Any], sha: str) -> tuple[list[str], bool]:
    """返回待测提交与完整回归标记，CI 自身改动在推送时验证全部任务。"""
    if event == "schedule":
        repo = "repos/" + os.environ["GITHUB_REPOSITORY"]
        run_id = os.environ["GITHUB_RUN_ID"]
        run = json.loads(_run("gh", "api", f"{repo}/actions/runs/{run_id}"))
        now = datetime.fromisoformat(run["created_at"]).astimezone(BEIJING)
        start = datetime.combine(now.date() - timedelta(days=1), time.min, tzinfo=BEIJING)
        if start < datetime.now(UTC) - timedelta(days=7):
            raise RuntimeError("GitHub 活动 API 的一周范围无法覆盖原运行的目标日期，不能安全重跑")
        # day 是滚动 24 小时，无法覆盖午夜后延迟触发的前一个自然日。
        pages = _pages(f"{repo}/activity?time_period=week&direction=desc&per_page=100")
        commits = nightly((item for page in pages for item in page), now)
        if not commits:
            return [], True
        since = (now - timedelta(days=2)).date().isoformat()
        runs = _pages(
            f"{repo}/actions/workflows/ci.yml/runs?event=workflow_dispatch"
            f"&status=success&created=%3E%3D{since}&per_page=100"
        )
        tested = {
            run["head_sha"]
            for page in runs
            for run in page["workflow_runs"]
            if datetime.fromisoformat(run["created_at"]) <= now
        }
        return [commit for commit in commits if commit not in tested], True
    if event == "workflow_dispatch":
        return [_sha(sha)], True
    if event == "pull_request":
        before = payload["pull_request"]["base"]["sha"]
    else:
        before = payload["before"]
    paths = _changed_paths(before, sha)
    # 默认分支尚未启用手动调度时，修复跨平台失败也能在同一分支复验。
    if event == "push":
        message = (payload.get("head_commit") or {}).get("message") or ""
        if "CI: full" in message.splitlines():
            return [_sha(sha)], True
    if paths is not None and not needs_ci(paths) and not _readme_removed(paths, sha):
        return [], False
    extended = event == "push" and (
        paths is None
        or any(
            path.startswith((".github/workflows/", "scripts/ci-")) or path == "scripts/ci_plan.py"
            for path in paths or ()
        )
    )
    return [_sha(sha)], extended


def main() -> None:
    """向工作流输出待测 SHA 列表和运行摘要。"""
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    commits, extended = select_commits(
        os.environ["GITHUB_EVENT_NAME"], payload, os.environ["GITHUB_SHA"]
    )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        print("commits=" + json.dumps(commits), file=output)
        print("extended=" + json.dumps(extended), file=output)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        print(
            "待测提交 " + ", ".join(commits) if commits else "无待测变更，跳过回归。", file=summary
        )


if __name__ == "__main__":
    main()
