"""在授予发布权限前核对候选版本、标签和同一主线提交的完整 CI。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path


def check_version(tag: str, root: Path) -> None:
    """只接受 RC 标签，并检查 Python、npm 和发布说明来自同一版本。"""
    match = re.fullmatch(
        r"v((?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*))-rc\.([1-9]\d*)", tag, re.ASCII
    )
    if not match:
        raise ValueError("仅允许 vX.Y.Z-rc.N 形式的预发布标签")
    python_version = f"{match[1]}rc{match[2]}"
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    if project["project"]["version"] != python_version:
        raise ValueError("pyproject.toml 与预发布标签不一致")
    package = json.loads((root / "frontend/package.json").read_text(encoding="utf-8"))
    if package["version"] != tag[1:]:
        raise ValueError("前端版本与预发布标签不一致")
    if not (root / "docs/release" / f"{tag}.md").read_text(encoding="utf-8").strip():
        raise ValueError("缺少预发布说明")


def check_jobs(sha: str, successful: set[str]) -> None:
    """拒绝仅有文档检查或缺少主线安全扫描、跨平台回归的运行。"""
    checks = {"backend", "frontend", "image (ubuntu-24.04)", "image (ubuntu-24.04-arm)"}
    for browser in ("chromium", "mobile", "offline", "firefox", "webkit"):
        checks.add(f"browser ({browser})")
    for os_name in ("ubuntu-24.04", "ubuntu-24.04-arm", "windows-2025", "macos-26"):
        for python in ("3.13", "3.14"):
            checks.add(f"compatibility ({os_name}, {python})")
    required = {"CI result", "security (python)", "security (javascript-typescript)"}
    required.update(f"Verify {sha} / {check}" for check in checks)
    if missing := required - successful:
        raise ValueError(f"缺少成功的主线检查 {sorted(missing)}")


def _run(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()  # noqa: S603


def main() -> None:
    """从 main 的只读任务调用，检查远端标签剥离后的提交及对应 CI。"""
    tag = os.environ["MERIDIAN_RELEASE_TAG"]
    sha = os.environ["GITHUB_SHA"]
    repo = os.environ["GITHUB_REPOSITORY"]
    check_version(tag, Path.cwd())
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("无效的提交 ID")
    for ref in ("HEAD", "refs/remotes/origin/main", f"refs/tags/{tag}^{{commit}}"):
        if _run("git", "rev-parse", "--verify", ref) != sha:
            raise ValueError(f"{ref} 未指向指定的主线提交")
    base = f"repos/{repo}/actions"
    endpoint = f"{base}/workflows/ci.yml/runs?branch=main&head_sha={sha}&event=push&per_page=1"
    runs = json.loads(_run("gh", "api", endpoint))["workflow_runs"]
    if not runs or runs[0]["conclusion"] != "success" or runs[0]["head_sha"] != sha:
        raise ValueError("该提交的最新主线 CI 尚未通过")
    jobs = json.loads(_run("gh", "api", f"{base}/runs/{runs[0]['id']}/jobs?per_page=100"))["jobs"]
    check_jobs(sha, {job["name"] for job in jobs if job["conclusion"] == "success"})


if __name__ == "__main__":
    main()
