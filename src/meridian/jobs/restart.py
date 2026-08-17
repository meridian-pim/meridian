"""进程重启策略。

不挂 docker.sock，也不 ``os._exit``。``exit`` 对本进程 SIGTERM，让 uvicorn
lifespan 跑完（停 worker / 调度器、dispose 引擎）。``touch`` 只给开发用的
``--reload`` 哨兵；只读容器镜像写不进去。
"""

from __future__ import annotations

import os
import signal
from pathlib import Path
from typing import Literal

from meridian.core.logging import get_logger

log = get_logger(__name__)

RestartStrategy = Literal["exit", "touch", "disabled"]

_SUPERVISOR_MARKERS = ("docker", "containerd", "systemd", "dumb-init", "supervisord")


def reload_touch_path() -> Path:
    """开发用：包目录下的 ``.reload``，uvicorn --reload 能看见。"""
    return Path(__file__).resolve().parent.parent / ".reload"


def _process_comm(pid: int) -> str | None:
    """读 ``/proc/<pid>/comm``；非 Linux 或进程已消失则 None。"""
    try:
        return (Path("/proc") / str(pid) / "comm").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def is_likely_supervised() -> bool:
    """PID==1 或 ppid==1 或父进程名像 docker/containerd/systemd/dumb-init/supervisord。"""
    pid = os.getpid()
    ppid = os.getppid()
    if pid == 1 or ppid == 1:
        return True
    name = _process_comm(ppid)
    if name is None:
        return False
    lowered = name.lower()
    return any(marker in lowered for marker in _SUPERVISOR_MARKERS)


def perform_restart(strategy: RestartStrategy) -> None:
    """按策略重启本进程。``disabled`` 只打警告；不要 ``os._exit``。"""
    if strategy == "disabled":
        log.warning("meridian.jobs.restart.disabled")
        return
    if strategy == "touch":
        path = reload_touch_path()
        path.touch()
        log.info("meridian.jobs.restart.touched", path=str(path))
        return
    os.kill(os.getpid(), signal.SIGTERM)
