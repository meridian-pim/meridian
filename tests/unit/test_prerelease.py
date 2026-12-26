"""预发布只允许匹配项目元数据且已完整验收的候选版本。"""

from pathlib import Path

import pytest
from scripts import check_prerelease

pytestmark = pytest.mark.unit
SHA = "1" * 40


def _metadata(root: Path) -> None:
    (root / "pyproject.toml").write_text('[project]\nversion = "1.10.0rc1"\n', encoding="utf-8")
    (root / "frontend").mkdir()
    (root / "frontend/package.json").write_text('{"version": "1.10.0-rc.1"}', encoding="utf-8")
    (root / "docs/release").mkdir(parents=True)
    (root / "docs/release/v1.10.0-rc.1.md").write_text("升级前备份", encoding="utf-8")


def test_match_version(tmp_path: Path) -> None:
    """Python 与 npm 分别遵循 PEP 440 和 SemVer，拒绝错版和空说明。"""
    _metadata(tmp_path)
    check_prerelease.check_version("v1.10.0-rc.1", tmp_path)
    with pytest.raises(ValueError, match="pyproject"):
        check_prerelease.check_version("v1.10.0-rc.2", tmp_path)
    (tmp_path / "docs/release/v1.10.0-rc.1.md").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="说明"):
        check_prerelease.check_version("v1.10.0-rc.1", tmp_path)
    (tmp_path / "frontend/package.json").write_text('{"version": "1.10.0"}', encoding="utf-8")
    with pytest.raises(ValueError, match="前端"):
        check_prerelease.check_version("v1.10.0-rc.1", tmp_path)


@pytest.mark.parametrize(
    "tag", ["latest", "v1.10.0", "v1.10.0-rc.0", "v01.10.0-rc.1", "v1.10.0-rc.1/dev"]
)
def test_reject_other_channels(tag: str, tmp_path: Path) -> None:
    """稳定版和其他非 RC 标签不能进入预发布流程。"""
    with pytest.raises(ValueError, match="仅允许"):
        check_prerelease.check_version(tag, tmp_path)


def test_require_full_main_ci() -> None:
    """文档跳过、旧提交验证、缺少安全检查或平台任务均不能放行。"""
    jobs = {"CI result", "security (python)", "security (javascript-typescript)"}
    prefix = f"Verify {SHA} / "
    checks = ["backend", "frontend", "image (ubuntu-24.04)", "image (ubuntu-24.04-arm)"]
    checks.extend(
        f"browser ({name})" for name in ("webkit", "chromium", "firefox", "mobile", "offline")
    )
    for name in ("macos-26", "windows-2025", "ubuntu-24.04", "ubuntu-24.04-arm"):
        checks.extend(f"compatibility ({name}, {version})" for version in ("3.13", "3.14"))
    jobs.update(prefix + check for check in checks)
    check_prerelease.check_jobs(SHA, jobs)
    with pytest.raises(ValueError):
        check_prerelease.check_jobs("2" * 40, jobs)
    with pytest.raises(ValueError):
        check_prerelease.check_jobs(SHA, {"CI result"})
    for name in jobs:
        with pytest.raises(ValueError):
            check_prerelease.check_jobs(SHA, jobs - {name})
