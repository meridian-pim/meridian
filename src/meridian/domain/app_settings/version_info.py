"""统一版本信息：嵌入戳优先，源码检出回落到 git，再不行用 ``dev``。"""

from __future__ import annotations

import functools
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from meridian.domain.app_settings import build_info

_DESCRIBE_LONG = re.compile(
    r"^(?P<tag>.+)-(?P<offset>\d+)-g(?P<short>[0-9a-f]+)$",
    re.IGNORECASE,
)
_FALLBACK_VERSION = "dev"
# 仓库根：src/meridian/domain/app_settings/version_info.py → 上四层
_REPO_ROOT = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class VersionInfo:
    version: str
    commit_id: str | None
    commit_offset: int


def _git(*args: str) -> str:
    out = subprocess.run(  # noqa: S603 — 固定调用本机 git，参数为常量元组
        ["git", *args],  # noqa: S607
        cwd=_REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    return out.stdout.strip()


def _from_git() -> VersionInfo | None:
    if not (_REPO_ROOT / ".git").exists():
        return None
    try:
        commit_id = _git("rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        described = _git("describe", "--tags", "--long")
    except (OSError, subprocess.SubprocessError):
        return VersionInfo(_FALLBACK_VERSION, commit_id, 0)
    matched = _DESCRIBE_LONG.match(described)
    if matched is None:
        return VersionInfo(described, commit_id, 0)
    return VersionInfo(
        matched.group("tag"),
        commit_id,
        int(matched.group("offset")),
    )


def _from_stamps() -> VersionInfo | None:
    version = build_info.VERSION
    commit_id = build_info.COMMIT_ID or build_info.GIT_COMMIT
    offset = build_info.COMMIT_OFFSET
    if version is not None:
        return VersionInfo(version, commit_id, 0 if offset is None else offset)
    # 旧镜像只烤了 GIT_COMMIT：不再调 git，版本站位 dev。
    if commit_id is not None or offset is not None:
        return VersionInfo(_FALLBACK_VERSION, commit_id, 0 if offset is None else offset)
    return None


@functools.lru_cache(maxsize=1)
def get_version_info() -> VersionInfo:
    stamped = _from_stamps()
    if stamped is not None:
        return stamped
    from_git = _from_git()
    if from_git is not None:
        return from_git
    return VersionInfo(_FALLBACK_VERSION, None, 0)


def clear_version_info_cache() -> None:
    """测试用：清掉 ``get_version_info`` 缓存。"""
    get_version_info.cache_clear()
