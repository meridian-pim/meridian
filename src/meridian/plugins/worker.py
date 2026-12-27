"""可信插件的单次子进程。父进程持有事务，子进程只交换有界 JSON 行。"""

from __future__ import annotations

import asyncio
import json
import os
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

_MAX_FRAME = 256 * 1024


class WorkerError(RuntimeError):
    """子进程退出或协议错误。异常中不携带插件输出。"""


async def invoke(
    directory: Path,
    request: dict[str, Any],
    dispatch: Callable[[dict[str, Any]], Awaitable[object]],
    *,
    deadline_seconds: float = 30,
) -> dict[str, Any]:
    """在插件自身环境执行一个请求，退出成功后才返回最终结果。"""
    root = directory if directory.is_absolute() else await asyncio.to_thread(directory.resolve)
    # 设备快照可能包含一整年的待办实例。仅宿主构造的只读投影使用较大上限。
    limit = 4 * 1024 * 1024 if "device" in request else _MAX_FRAME
    async with asyncio.timeout(deadline_seconds):
        process = await asyncio.create_subprocess_exec(
            str(root / ".venv/bin/python"),
            "-I",
            "-B",
            "-u",
            "-m",
            "meridian_sdk",
            cwd=root,
            env={"LANG": "C.UTF-8"},
            start_new_session=True,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=limit,
        )
        try:
            reader, writer = process.stdout, process.stdin
            if reader is None or writer is None:
                raise WorkerError("无法建立插件连接")
            reply: object = request
            for _ in range(1024):
                data = json.dumps(reply, allow_nan=False, ensure_ascii=False).encode()
                if len(data) > limit:
                    raise WorkerError("宿主响应过大")
                writer.write(data + b"\n")
                await writer.drain()
                try:
                    frame = json.loads(await reader.readline())
                except (ValueError, RecursionError) as exc:
                    raise WorkerError("插件意外退出或响应无效") from exc
                if not isinstance(frame, dict):
                    raise WorkerError("插件响应格式无效")
                if "result" in frame:
                    result = frame["result"]
                    writer.close()
                    if not isinstance(result, dict) or await reader.read(1) or await process.wait():
                        raise WorkerError("插件未正常结束")
                    return result
                reply = await dispatch(frame)
            raise WorkerError("插件请求次数超限")
        finally:
            # 同组清理子进程启动的辅助程序，避免管道一直被占用。
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            if process.stdin:
                process.stdin.close()
            with suppress(TimeoutError):
                async with asyncio.timeout(2):
                    if process.stdout:
                        while await process.stdout.read(65536):
                            pass
                    await process.wait()
