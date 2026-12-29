"""单机服务进程的本地崩溃记录。数据库预检之前即可使用。"""

from __future__ import annotations  # noqa: I001

from collections import deque
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager, suppress
from pathlib import Path
from typing import BinaryIO, Literal, Self
from uuid import UUID, uuid4
import asyncio
import builtins
import errno
import os
import re
import sys

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

from meridian import __version__
from meridian.core.clock import get_clock
from meridian.core.logging import get_logger
from meridian.domain.app_settings import build_info

log = get_logger("meridian.crash_reports")
_MAX_REPORTS = 50
_MAX_BYTES = 4096
_SLOTS = 16
_VERSION = r"^v?[0-9]+([.][0-9]+){1,3}(-?(alpha|beta|rc)[.]?[0-9]+)?$"
# 只输出固定的宿主模块名和行号，不从代码对象复制文件名、函数名、源码或参数。
_MODULES = frozenset(
    {
        "meridian.cli",
        "meridian.main",
        "meridian.core.config",
        "meridian.db.bootstrap",
        "meridian.db.session",
        "meridian.db.migrate",
        "meridian.domain.app_settings.service",
        "meridian.jobs.runtime",
        "meridian.jobs.scheduler",
        "meridian.plugins.loader",
        "meridian.plugins.mount",
        "meridian.mcp.server",
        "uvicorn.server",
        "uvicorn.config",
    }
)
_EXCEPTIONS = {
    cls
    for cls in vars(builtins).values()
    if isinstance(cls, type) and issubclass(cls, BaseException)
} | {ValidationError}
_CUSTOM_ERRORS = {
    "DatabaseBootstrapError": "meridian.db.bootstrap",
    "PluginStartupError": "meridian.plugins.errors",
}
_ALLOWED_NAMES = {cls.__name__ for cls in _EXCEPTIONS} | set(_CUSTOM_ERRORS)


class _Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    version: str = Field(pattern=_VERSION, max_length=48)
    last_confirmed_at: AwareDatetime


class CrashReport(_Run):
    """仅含可公开给管理员的固定字段。未知退出只能确定发现时间。"""

    kind: Literal["startup", "runtime", "unknown"]
    recorded_at: AwareDatetime
    exception_type: str | None
    stack: list[str] = Field(max_length=12)

    @field_validator("exception_type")
    @classmethod
    def _validate_exception(cls, name: str | None) -> str | None:
        if name is None or name in _ALLOWED_NAMES:
            return name
        raise ValueError("未知异常类型")

    @field_validator("stack")
    @classmethod
    def _validate_stack(cls, frames: list[str]) -> list[str]:
        for item in frames:
            module, _, line = item.partition(":")
            if module not in _MODULES or not re.fullmatch("[0-9]{1,8}", line):
                raise ValueError("非法堆栈帧")
        return frames


def _describe(exc: BaseException) -> tuple[str, list[str]]:
    # 配置、预检和插件装配会将异常转为 SystemExit，保留原异常的白名单摘要。
    if isinstance(exc, SystemExit):
        exc = exc.__cause__ or exc.__context__ or exc
    cls = type(exc)
    name = cls.__name__ if cls in _EXCEPTIONS else "Exception"
    if cls.__name__ in _CUSTOM_ERRORS and cls.__module__ == _CUSTOM_ERRORS[cls.__name__]:
        name = cls.__name__
    frames: deque[str] = deque(maxlen=12)
    tb = exc.__traceback__
    while tb is not None:
        module = tb.tb_frame.f_globals.get("__name__")
        if type(module) is str and module in _MODULES and tb.tb_lineno is not None:
            frames.append(f"{module}:{tb.tb_lineno}")
        tb = tb.tb_next
    return name, list(frames)


def _warn(exc: Exception) -> None:
    # 不把存储路径或异常消息交给日志收集器；日志设施本身也可能已失效。
    with suppress(Exception):
        log.warning("meridian.crash_reports.unavailable", error_type=type(exc).__name__)


def _try_lock(lock: BinaryIO) -> bool:
    """非阻塞地独占槽位。句柄关闭或进程退出时由系统释放锁。"""
    if sys.platform == "win32":
        import msvcrt

        # Windows 允许锁定 EOF 以外的区域。空锁文件也始终锁同一个字节。
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno == errno.EACCES:
                return False
            raise
    else:
        import fcntl

        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def _read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError
    with path.open("rb") as file:
        data = file.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("崩溃记录超出大小限制")
    return data


def _write(path: Path, record: _Run, slot: Path) -> None:
    data = record.model_dump_json().encode()
    if len(data) > _MAX_BYTES:
        raise ValueError("崩溃记录超出大小限制")
    # 每个持锁槽位只用一个临时文件。即使在写入中途断电也不会读到半条记录。
    temp = slot.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    with temp.open("xb") as file:
        # Windows 文件继承专用目录的 ACL。POSIX 另限制文件本身的权限。
        if sys.platform != "win32":
            os.fchmod(file.fileno(), 0o600)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    temp.replace(path)
    _sync_directory(path.parent)


def _sync_directory(directory: Path) -> None:
    # Windows CRT 不能按普通文件打开目录。文件本身已在原子替换前同步。
    if sys.platform != "win32":
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _report_path(directory: Path, run_id: UUID) -> Path:
    return directory / f"{run_id.hex}.json"


def _load(directory: Path, run_id: UUID) -> CrashReport | None:
    try:
        report = CrashReport.model_validate_json(_read(_report_path(directory, run_id)))
        if report.id == run_id:
            return report
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as exc:
        _warn(exc)
    return None


class CrashJournal:
    """一个服务进程独占一个文件锁，退出时由内核释放，跨 PID 命名空间有效。"""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock: BinaryIO | None = None
        self._marker: Path | None = None
        self._run: _Run
        self._writable = False
        self._running = False
        self._failed_run = False

    @property
    def available(self) -> bool:
        """当前进程是否能记录异常退出。"""
        return self._lock is not None and self._writable

    def get(self, run_id: UUID) -> CrashReport | None:
        """只读指定运行 ID 的报告。"""
        return _load(self.directory, run_id)

    def reports(self) -> list[CrashReport]:
        """按捕获或发现时间倒序返回保留的记录。"""
        records = []
        for path in self.directory.iterdir():
            if re.fullmatch("[0-9a-f]{32}\\.json", path.name):
                report = self.get(UUID(hex=path.stem))
                if report is not None:
                    records.append(report)
        return sorted(records, key=lambda item: (item.recorded_at, item.id), reverse=True)

    def _save(self, report: CrashReport, marker: Path) -> None:
        path = _report_path(self.directory, report.id)
        if not path.exists():
            _write(path, report, marker)
        marker.unlink(missing_ok=True)
        for old in self.reports()[_MAX_REPORTS:]:
            _report_path(self.directory, old.id).unlink(missing_ok=True)

    def _recover(self, marker: Path) -> None:
        try:
            previous = _Run.model_validate_json(_read(marker))
        except FileNotFoundError:
            return
        except ValueError as exc:
            _warn(exc)
            marker.unlink(missing_ok=True)
            return
        self._save(
            CrashReport(
                **previous.model_dump(),
                kind="unknown",
                recorded_at=get_clock().now(),
                exception_type=None,
                stack=[],
            ),
            marker,
        )

    def _start(self) -> None:
        version = build_info.VERSION or ""
        if len(version) > 48 or not re.fullmatch(_VERSION, version):
            version = __version__
        self._run = _Run(id=uuid4(), version=version, last_confirmed_at=get_clock().now())
        self._running = self._failed_run = False
        self.directory = self.directory.absolute()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        for index in range(_SLOTS):
            marker = self.directory / f"meridian-{index}.running"
            if self._lock is not None and not marker.exists():
                continue
            lock = marker.with_suffix(".lock").open("a+b")
            try:
                if not _try_lock(lock):
                    continue
                self._recover(marker)
                if self._lock is None:
                    try:
                        _write(marker, self._run, marker)
                    except Exception:
                        marker.unlink(missing_ok=True)
                        raise
                    self._lock = lock
                    self._marker = marker
                    self._writable = True
            finally:
                if lock is not self._lock:
                    lock.close()
        if not self.available:
            log.warning("meridian.crash_reports.no_free_slot")

    async def confirm_running(self) -> None:
        """由 Uvicorn 主循环定期确认进程仍在运行，时间仅作为下界。"""
        self._running = True
        if self._marker is None:
            return
        try:
            self._run.last_confirmed_at = get_clock().now()
            await asyncio.to_thread(_write, self._marker, self._run, self._marker)
            self._writable = True
        except Exception as exc:
            # 保留锁和上一次成功的标记，下个周期仍会重试。
            self._writable = False
            _warn(exc)

    def _failed(self, exc: BaseException) -> None:
        if self._failed_run or self._marker is None:
            return
        if isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError)) or (
            isinstance(exc, SystemExit) and exc.code in (None, 0)
        ):
            return
        # 落盘失败也保留原运行标记，下次能写入时仍可报告未知退出。
        self._failed_run = True
        try:
            name, stack = _describe(exc)
            report = CrashReport(
                **self._run.model_dump(),
                kind="runtime" if self._running else "startup",
                recorded_at=get_clock().now(),
                exception_type=name,
                stack=stack,
            )
            self._save(report, self._marker)
        except Exception as error:
            _warn(error)

    def _clean(self) -> None:
        if self._marker is not None and not self._failed_run:
            try:
                if self._marker.exists():
                    self._marker.unlink()
                    _sync_directory(self.directory)
            except Exception as exc:
                _warn(exc)

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Uvicorn 会吸收 lifespan 异常，且优雅停机后会重新发出 SIGTERM。"""
        try:
            yield
        except BaseException as exc:
            # 主循环异常会取消 lifespan，交由最外层 monitor 记录真正的退出原因。
            if not isinstance(exc, asyncio.CancelledError):
                try:
                    await asyncio.to_thread(self._failed, exc)
                except Exception as error:
                    _warn(error)
            raise
        else:
            try:
                await asyncio.to_thread(self._clean)
            except Exception as error:
                _warn(error)

    @contextmanager
    def monitor(self) -> Iterator[Self]:
        """覆盖工厂、启动、主循环和退出。任何记录故障都不能替代原异常。"""
        try:
            self._start()
        except Exception as exc:
            _warn(exc)
        try:
            yield self
        except BaseException as exc:
            self._failed(exc)
            raise
        finally:
            self._clean()
            if self._lock is not None:
                with suppress(OSError):
                    self._lock.close()
                self._lock = None
                self._marker = None
