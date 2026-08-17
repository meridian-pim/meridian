"""重启策略：exit 发 SIGTERM，touch 点 `.reload`，disabled 只打日志。"""

from __future__ import annotations

import signal
from pathlib import Path

import pytest

from meridian.jobs.restart import (
    is_likely_supervised,
    perform_restart,
    reload_touch_path,
)

pytestmark = pytest.mark.unit


def test_reload_touch_path_is_package_dot_reload() -> None:
    path = reload_touch_path()
    assert path.name == ".reload"
    assert path.parent.name == "meridian"


def test_perform_restart_exit_sends_sigterm(monkeypatch: pytest.MonkeyPatch) -> None:
    killed: list[tuple[int, int]] = []
    monkeypatch.setattr("meridian.jobs.restart.os.getpid", lambda: 4242)
    monkeypatch.setattr(
        "meridian.jobs.restart.os.kill",
        lambda pid, sig: killed.append((pid, sig)),
    )
    perform_restart("exit")
    assert killed == [(4242, signal.SIGTERM)]


def test_perform_restart_touch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / ".reload"
    monkeypatch.setattr("meridian.jobs.restart.reload_touch_path", lambda: target)
    touched: list[Path] = []
    original = Path.touch

    def _touch(self: Path, *args: object, **kwargs: object) -> None:
        del args, kwargs
        touched.append(self)
        original(self)

    monkeypatch.setattr(Path, "touch", _touch)
    perform_restart("touch")
    assert touched == [target]
    assert target.is_file()


def test_perform_restart_disabled_does_not_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("disabled 不应发信号")

    monkeypatch.setattr("meridian.jobs.restart.os.kill", _boom)
    perform_restart("disabled")


def test_is_likely_supervised_pid_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("meridian.jobs.restart.os.getpid", lambda: 1)
    monkeypatch.setattr("meridian.jobs.restart.os.getppid", lambda: 0)
    monkeypatch.setattr("meridian.jobs.restart._process_comm", lambda _pid: None)
    assert is_likely_supervised() is True


def test_is_likely_supervised_ppid_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("meridian.jobs.restart.os.getpid", lambda: 12)
    monkeypatch.setattr("meridian.jobs.restart.os.getppid", lambda: 1)
    monkeypatch.setattr("meridian.jobs.restart._process_comm", lambda _pid: "python")
    assert is_likely_supervised() is True


@pytest.mark.parametrize(
    "comm",
    ("dockerd", "containerd-shim", "systemd", "dumb-init", "supervisord"),
)
def test_is_likely_supervised_parent_name(monkeypatch: pytest.MonkeyPatch, comm: str) -> None:
    monkeypatch.setattr("meridian.jobs.restart.os.getpid", lambda: 20)
    monkeypatch.setattr("meridian.jobs.restart.os.getppid", lambda: 19)
    monkeypatch.setattr("meridian.jobs.restart._process_comm", lambda _pid: comm)
    assert is_likely_supervised() is True


def test_is_likely_supervised_plain_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("meridian.jobs.restart.os.getpid", lambda: 20)
    monkeypatch.setattr("meridian.jobs.restart.os.getppid", lambda: 19)
    monkeypatch.setattr("meridian.jobs.restart._process_comm", lambda _pid: "zsh")
    assert is_likely_supervised() is False
