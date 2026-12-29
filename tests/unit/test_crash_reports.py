"""宿主退出证据只包含白名单字段，并且每次运行最多留一条。"""

from __future__ import annotations

import multiprocessing
import os
import subprocess
import sys
from multiprocessing.connection import Connection
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from meridian import __version__
from meridian.domain.error_log import crashes
from meridian.domain.error_log.crashes import CrashJournal

pytestmark = pytest.mark.unit


def _wait_for_kill(directory: Path, conn: Connection) -> None:
    with CrashJournal(directory).monitor() as journal:
        conn.send(journal.available)
        conn.recv()


def test_busy_slot_is_untouched_and_reusable_after_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crashes, "_SLOTS", 1)
    marker = tmp_path / "meridian-0.running"
    with CrashJournal(tmp_path).monitor() as owner:
        assert owner.available
        original = marker.read_bytes()
        with CrashJournal(tmp_path).monitor() as peer:
            assert not peer.available
            assert not peer.reports()
        assert marker.read_bytes() == original
    assert not marker.exists()
    with CrashJournal(tmp_path).monitor() as restarted:
        assert restarted.available and not restarted.reports()
        assert marker.read_bytes() != original


def test_killed_process_is_discovered_once_but_live_peer_is_ignored(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=_wait_for_kill, args=(tmp_path, child))
    process.start()
    try:
        assert parent.poll(30) and parent.recv()
        with CrashJournal(tmp_path).monitor() as peer:
            assert peer.available and not peer.reports()
            process.kill()
            process.join(10)
            assert process.exitcode is not None
            with CrashJournal(tmp_path).monitor() as restarted:
                (report,) = restarted.reports()
                assert report.kind == "unknown"
                assert report.last_confirmed_at <= report.recorded_at
                assert report.exception_type is None and report.stack == []
                assert report.version == __version__
    finally:
        if process.is_alive():
            process.kill()
            process.join(10)
        parent.close()
        child.close()
    with CrashJournal(tmp_path).monitor() as again:
        assert again.reports() == [report]
    assert not list(tmp_path.glob("*.running"))


def test_config_startup_crash_redacted_before_storage(tmp_path: Path) -> None:
    env = {
        "APP_SECRET": "do-not-copy-secret",
        "DATABASE_URL": "postgresql://user:do-not-copy-password@localhost/test",
    }
    if sys.platform == "win32":
        # env 会替换整个子进程环境。仅保留 Windows 启动解释器所需的系统路径。
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        if "SYSTEMDRIVE" in os.environ:
            env["SYSTEMDRIVE"] = os.environ["SYSTEMDRIVE"]
    process = subprocess.run(  # noqa: S603 - 固定调用当前解释器，配置校验前不接触数据库。
        [sys.executable, "-m", "meridian", "serve", "--port", "0", "--crash-dir", str(tmp_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        timeout=45,
    )
    assert process.returncode == 1
    if b"APP_SECRET" not in process.stderr:
        pytest.fail("子进程退出，但未报告预期的 APP_SECRET 配置校验错误")
    (report,) = CrashJournal(tmp_path).reports()
    assert report.kind == "startup" and report.exception_type == "ValidationError"
    assert any(frame.startswith("meridian.core.config:") for frame in report.stack)
    for path in tmp_path.iterdir():
        assert path.stat().st_size <= 4096
        text = path.read_text()
        assert "do-not-copy" not in text and "DATABASE_URL" not in text
        assert "/" not in text and "APP_SECRET" not in text


async def test_lifespan_and_outer_failure_share_one_record(tmp_path: Path) -> None:
    journal = CrashJournal(tmp_path)
    with pytest.raises(SystemExit), journal.monitor():
        await journal.confirm_running()
        try:
            async with journal.lifespan():
                raise RuntimeError("private request body")
        except RuntimeError:
            raise SystemExit(3) from None
    (report,) = journal.reports()
    assert report.kind == "runtime" and report.exception_type == "RuntimeError"
    assert "private" not in report.model_dump_json()


async def test_clean_exit_and_unavailable_storage(tmp_path: Path) -> None:
    with CrashJournal(tmp_path).monitor() as journal:
        async with journal.lifespan():
            assert journal.available
    with pytest.raises(SystemExit), CrashJournal(tmp_path).monitor():
        raise SystemExit(0)
    assert not journal.reports()
    invalid = tmp_path / "file"
    invalid.touch()
    with pytest.raises(RuntimeError, match="original"), CrashJournal(invalid).monitor() as disabled:
        assert not disabled.available
        raise RuntimeError("original")


def test_corrupt_records_are_skipped_and_history_is_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crashes, "_MAX_REPORTS", 2)
    (tmp_path / "meridian-0.running").write_text("truncated")
    (tmp_path / f"{uuid4().hex}.json").write_text("x" * 4097)
    for _ in range(4):
        with pytest.raises(ValueError), CrashJournal(tmp_path).monitor():
            raise ValueError("private")
    reports = CrashJournal(tmp_path).reports()
    assert len(reports) == 2 and reports[0].recorded_at >= reports[1].recorded_at
    assert all(report.kind == "startup" for report in reports)


def test_failed_write_preserves_exit_evidence_and_original_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_space(path: Path, record: object, slot: Path) -> None:
        raise OSError("synthetic disk full")

    with (
        monkeypatch.context() as patch,
        pytest.raises(RuntimeError, match="original"),
        CrashJournal(tmp_path).monitor(),
    ):
        patch.setattr(crashes, "_write", no_space)
        raise RuntimeError("original")
    with CrashJournal(tmp_path).monitor() as next_run:
        (report,) = next_run.reports()
        assert report.kind == "unknown" and report.stack == []


def test_recovery_after_interrupted_commit_is_idempotent(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError), CrashJournal(tmp_path).monitor():
        # 模拟报告已原子发布，但强杀发生在删除运行标记之前。
        (marker,) = tmp_path.glob("*.running")
        old = marker.read_bytes()
        raise RuntimeError
    marker.write_bytes(old)
    with CrashJournal(tmp_path).monitor() as next_run:
        (report,) = next_run.reports()
        assert report.kind == "startup" and report.exception_type == "RuntimeError"


async def test_confirmation_status_recovers_after_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with CrashJournal(tmp_path).monitor() as journal:
        statuses = [journal.available]
        with monkeypatch.context() as patch:
            patch.setattr(crashes, "_write", Mock(side_effect=OSError("disk full")))
            await journal.confirm_running()
            statuses.append(journal.available)
        with CrashJournal(tmp_path).monitor() as peer:
            assert peer.available and not peer.reports()
        await journal.confirm_running()
        statuses.append(journal.available)
        assert statuses == [True, False, True]
    assert not journal.reports()
