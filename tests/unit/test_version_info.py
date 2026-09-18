"""版本解析：嵌入戳优先，否则 git，再否则 ``dev``。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from meridian.domain.app_settings import build_info
from meridian.domain.app_settings.version_info import (
    VersionInfo,
    clear_version_info_cache,
    get_version_info,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset_version_cache() -> Iterator[None]:
    clear_version_info_cache()
    yield
    clear_version_info_cache()


def test_stamped_version_wins_over_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build_info, "VERSION", "v1.500.0")
    monkeypatch.setattr(build_info, "COMMIT_ID", "abc123")
    monkeypatch.setattr(build_info, "COMMIT_OFFSET", 3)
    monkeypatch.setattr(build_info, "GIT_COMMIT", None)

    with patch(
        "meridian.domain.app_settings.version_info._from_git",
        side_effect=AssertionError("must not call git"),
    ):
        assert get_version_info() == VersionInfo("v1.500.0", "abc123", 3)


def test_legacy_git_commit_stamp_without_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build_info, "VERSION", None)
    monkeypatch.setattr(build_info, "COMMIT_ID", None)
    monkeypatch.setattr(build_info, "COMMIT_OFFSET", None)
    monkeypatch.setattr(build_info, "GIT_COMMIT", "deadbeef")

    assert get_version_info() == VersionInfo("dev", "deadbeef", 0)


def test_fallback_when_no_stamp_and_no_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build_info, "VERSION", None)
    monkeypatch.setattr(build_info, "COMMIT_ID", None)
    monkeypatch.setattr(build_info, "COMMIT_OFFSET", None)
    monkeypatch.setattr(build_info, "GIT_COMMIT", None)

    with patch(
        "meridian.domain.app_settings.version_info._from_git",
        return_value=None,
    ):
        assert get_version_info() == VersionInfo("dev", None, 0)


def test_parses_git_describe_long(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(build_info, "VERSION", None)
    monkeypatch.setattr(build_info, "COMMIT_ID", None)
    monkeypatch.setattr(build_info, "COMMIT_OFFSET", None)
    monkeypatch.setattr(build_info, "GIT_COMMIT", None)
    monkeypatch.setattr(
        "meridian.domain.app_settings.version_info._REPO_ROOT",
        tmp_path,
    )
    (tmp_path / ".git").mkdir()

    def fake_git(*args: str) -> str:
        if args[:2] == ("rev-parse", "HEAD"):
            return "0123456789abcdef0123456789abcdef01234567"
        if args[:3] == ("describe", "--tags", "--long"):
            return "v1.500.0-3-g0123456"
        raise AssertionError(args)

    with patch("meridian.domain.app_settings.version_info._git", side_effect=fake_git):
        assert get_version_info() == VersionInfo(
            "v1.500.0",
            "0123456789abcdef0123456789abcdef01234567",
            3,
        )


def test_no_tags_uses_dev_placeholder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(build_info, "VERSION", None)
    monkeypatch.setattr(build_info, "COMMIT_ID", None)
    monkeypatch.setattr(build_info, "COMMIT_OFFSET", None)
    monkeypatch.setattr(build_info, "GIT_COMMIT", None)
    monkeypatch.setattr(
        "meridian.domain.app_settings.version_info._REPO_ROOT",
        tmp_path,
    )
    (tmp_path / ".git").mkdir()

    def fake_git(*args: str) -> str:
        if args[:2] == ("rev-parse", "HEAD"):
            return "abcdef"
        raise OSError("no tags")

    with patch("meridian.domain.app_settings.version_info._git", side_effect=fake_git):
        assert get_version_info() == VersionInfo("dev", "abcdef", 0)
