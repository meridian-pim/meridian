"""任务描述符注册表。

本模块只覆盖任务元数据（定时、超时、并行策略、依赖与重试），不含执行实现、队列或 worker。
具体任务在 ``jobs/tasks/*.py`` 里 ``register``；本模块禁止 import domain / db / jobs.tasks。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from meridian.core.errors import UnknownJobError
from meridian.core.settings_registry import OnChange, SettingDescriptor, SettingType

_NAME_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._][a-z][a-z0-9]*)*$")
_SETTINGS_PREFIX_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_PLUGIN_SETTING_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_RESERVED_PAYLOAD_KEYS = frozenset({"_trigger", "_actor_id", "_resume"})
MAX_JOB_WORKER_CONCURRENCY = 4

_CRON_TIME_NOTES = (
    "时刻按 scheduler.tzid 解释；改 hour/minute 后 --apply 才重排本进程 APScheduler。"
    "多 worker 时 reschedule 只作用于本进程。"
)
_INTERVAL_NOTES = (
    "改 interval_seconds 后 --apply 才重排本进程 APScheduler。"
    "多 worker 时 reschedule 只作用于本进程。"
)


class JobRegistryError(RuntimeError):
    """描述符登记本身出错：重复 name、非法 name / settings_prefix 形状。导入期就该炸。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDescriptor:
    """任务声明式配置；未显式设置时允许并行且不设置运行超时。"""

    name: str
    title: str
    description: str
    default_cron: str | None = None
    default_interval_seconds: int | None = None
    timeout_seconds: int | None = None
    max_attempts: int = 3
    backoff_seconds: tuple[int, ...] = (30, 120, 600)
    parallel: bool = True
    max_concurrent_runs: int = 1
    after: str | None = None
    after_condition: Literal["always", "success", "failure"] = "always"
    concurrency_key: str | None = None
    concurrency_key_payload_fields: tuple[str, ...] = ()
    resumable: bool = False
    hidden: bool = False
    settings_prefix: str | None = None
    schedule_hour_key: str | None = None
    schedule_minute_key: str | None = None
    schedule_interval_key: str | None = None


def _flat_job_name(name: str) -> str:
    return name.replace(".", "_")


class JobRegistry:
    """可构造独立实例，便于单元测试不污染进程单例。"""

    def __init__(self) -> None:
        self._descriptors: dict[str, JobDescriptor] = {}

    def register(self, descriptor: JobDescriptor) -> None:
        if _NAME_RE.fullmatch(descriptor.name) is None:
            raise JobRegistryError(
                f"非法任务名 {descriptor.name!r}：必须匹配 "
                r"^[a-z][a-z0-9]*(?:[._][a-z][a-z0-9]*)*$"
            )
        if descriptor.name in self._descriptors:
            raise JobRegistryError(f"重复登记任务 {descriptor.name}")
        if descriptor.timeout_seconds is not None and (
            isinstance(descriptor.timeout_seconds, bool)
            or not isinstance(descriptor.timeout_seconds, int)
            or descriptor.timeout_seconds < 1
        ):
            raise JobRegistryError(f"{descriptor.name} 的 timeout_seconds 必须 ≥ 1")
        if not isinstance(descriptor.parallel, bool):
            raise JobRegistryError(f"{descriptor.name} 的 parallel 必须是布尔值")
        if (
            isinstance(descriptor.max_concurrent_runs, bool)
            or not isinstance(descriptor.max_concurrent_runs, int)
            or not 1 <= descriptor.max_concurrent_runs <= MAX_JOB_WORKER_CONCURRENCY
        ):
            raise JobRegistryError(
                f"{descriptor.name} 的 max_concurrent_runs 必须在 1–{MAX_JOB_WORKER_CONCURRENCY} 之间"
            )
        if descriptor.after is not None and _NAME_RE.fullmatch(descriptor.after) is None:
            raise JobRegistryError(f"{descriptor.name} 的 after 不是合法任务名")
        if descriptor.after == descriptor.name:
            raise JobRegistryError(f"{descriptor.name} 不能依赖自身")
        if descriptor.after_condition not in {"always", "success", "failure"}:
            raise JobRegistryError(
                f"{descriptor.name} 的 after_condition 必须是 always / success / failure"
            )
        if descriptor.after is None and descriptor.after_condition != "always":
            raise JobRegistryError(
                f"{descriptor.name} 未设置 after，不能设置 after_condition"
            )
        if descriptor.max_attempts < 1:
            raise JobRegistryError(f"{descriptor.name} 的 max_attempts 必须 ≥ 1")
        if any(delay < 1 for delay in descriptor.backoff_seconds):
            raise JobRegistryError(f"{descriptor.name} 的 backoff_seconds 每项必须 ≥ 1")
        if descriptor.default_cron is not None and not descriptor.default_cron.strip():
            raise JobRegistryError(f"{descriptor.name} 的 default_cron 为空字符串，请用 None")
        if descriptor.default_cron is not None and descriptor.default_interval_seconds is not None:
            raise JobRegistryError(
                f"{descriptor.name} 不能同时设置 default_cron 与 default_interval_seconds"
            )
        if (
            descriptor.default_interval_seconds is not None
            and descriptor.default_interval_seconds < 1
        ):
            raise JobRegistryError(f"{descriptor.name} 的 default_interval_seconds 必须 ≥ 1")
        if descriptor.schedule_hour_key is not None and not descriptor.default_cron:
            raise JobRegistryError(
                f"{descriptor.name} 的 schedule_hour_key 只能与 default_cron 同时设置"
            )
        if descriptor.schedule_minute_key is not None and not descriptor.default_cron:
            raise JobRegistryError(
                f"{descriptor.name} 的 schedule_minute_key 只能与 default_cron 同时设置"
            )
        if (
            descriptor.schedule_interval_key is not None
            and descriptor.default_interval_seconds is None
        ):
            raise JobRegistryError(
                f"{descriptor.name} 的 schedule_interval_key 只能与 default_interval_seconds 同时设置"
            )
        if descriptor.schedule_interval_key is not None and (
            descriptor.schedule_hour_key is not None or descriptor.schedule_minute_key is not None
        ):
            raise JobRegistryError(
                f"{descriptor.name} 不能同时设置 schedule_interval_key 与 schedule_hour/minute_key"
            )
        for key in (
            descriptor.schedule_hour_key,
            descriptor.schedule_minute_key,
            descriptor.schedule_interval_key,
        ):
            if key is None:
                continue
            if _PLUGIN_SETTING_NAME_RE.fullmatch(key) is None:
                raise JobRegistryError(
                    f"{descriptor.name} 的 schedule key {key!r} 必须匹配 ^[a-z][a-z0-9_]*$"
                )
        self._descriptors[descriptor.name] = descriptor

    def discard(self, name: str) -> None:
        """去掉一条描述符。插件热重载测试用；一等任务不要调用。"""
        self._descriptors.pop(name, None)

    def names(self) -> tuple[str, ...]:
        return tuple(self._descriptors)

    def get(self, name: str) -> JobDescriptor:
        descriptor = self._descriptors.get(name)
        if descriptor is None:
            raise UnknownJobError(f"未知任务 {name}")
        return descriptor

    def descriptors(self, *, include_hidden: bool = False) -> tuple[JobDescriptor, ...]:
        """按 name 排序返回已登记任务。默认排除 ``hidden=True``。"""
        items = (self._descriptors[name] for name in sorted(self._descriptors))
        if include_hidden:
            return tuple(items)
        return tuple(item for item in items if not item.hidden)

    def scheduled(self) -> tuple[JobDescriptor, ...]:
        """有 ``default_cron`` 的任务，含 hidden。hidden 定时任务仍接收 cron tick。"""
        return tuple(
            item for item in self.descriptors(include_hidden=True) if item.default_cron is not None
        )

    def interval_scheduled(self) -> tuple[JobDescriptor, ...]:
        """有 ``default_interval_seconds`` 的任务，含 hidden。hidden 间隔任务仍接收 interval tick。"""
        return tuple(
            item
            for item in self.descriptors(include_hidden=True)
            if item.default_interval_seconds is not None
        )

    def validate_dependencies(self) -> None:
        """检查 After 引用的任务存在且依赖图无环。"""
        for descriptor in self._descriptors.values():
            if descriptor.after is not None and descriptor.after not in self._descriptors:
                raise JobRegistryError(
                    f"{descriptor.name} 依赖未登记任务 {descriptor.after}"
                )

        visited: set[str] = set()
        visiting: set[str] = set()

        def visit(name: str) -> None:
            if name in visited:
                return
            if name in visiting:
                raise JobRegistryError(f"任务 After 依赖存在循环，涉及 {name}")
            visiting.add(name)
            predecessor = self._descriptors[name].after
            if predecessor is not None:
                visit(predecessor)
            visiting.remove(name)
            visited.add(name)

        for name in self._descriptors:
            visit(name)


JOBS = JobRegistry()


def register(descriptor: JobDescriptor) -> None:
    JOBS.register(descriptor)


def plugin_schedule_admin_keys(plugin_id: str) -> set[str]:
    """返回指定插件已登记任务里用作调度覆盖的 admin 设置名。"""
    prefix = f"plugin.{plugin_id}."
    keys: set[str] = set()
    for descriptor in JOBS.descriptors(include_hidden=True):
        if not descriptor.name.startswith(prefix):
            continue
        if descriptor.schedule_hour_key is not None:
            keys.add(descriptor.schedule_hour_key)
        if descriptor.schedule_minute_key is not None:
            keys.add(descriptor.schedule_minute_key)
        if descriptor.schedule_interval_key is not None:
            keys.add(descriptor.schedule_interval_key)
    return keys


def resolve_concurrency_key(
    descriptor: JobDescriptor,
    payload: Mapping[str, object] | None = None,
) -> str:
    """由描述符与 payload 字段拼出 advisory lock 键。

    基底为 ``concurrency_key`` 或 ``name``。``concurrency_key_payload_fields``
    为空则只返回基底；否则按字段顺序把值用 ``:`` 拼在后面，缺失或 None 记为空段。
    保留键（``_trigger`` / ``_actor_id`` / ``_resume``）即使出现在字段列表里也视为缺失。
    """
    base = descriptor.concurrency_key or descriptor.name
    fields = descriptor.concurrency_key_payload_fields
    if not fields:
        return base
    parts = [base]
    for field in fields:
        if field in _RESERVED_PAYLOAD_KEYS or payload is None:
            parts.append("")
            continue
        value = payload.get(field)
        parts.append("" if value is None else str(value))
    return ":".join(parts)


def cron_job_descriptors(
    name: str,
    *,
    hour: int,
    minute: int,
    max_attempts: int = 3,
    enabled: bool = True,
    settings_prefix: str = "jobs",
) -> tuple[SettingDescriptor, ...]:
    """生成 ``<settings_prefix>.<flat>_enabled`` / ``_hour`` / ``_minute`` / ``_max_attempts``。

    ``settings_prefix`` 默认 ``jobs``，须为单个 group 段（``^[a-z][a-z0-9_]*$``，不含点），
    以便键恰好 ``group.name``。``flat`` 把任务名里的 ``.`` 换成 ``_``。hour / minute 的
    ``on_change`` 为 ``RESCHEDULE_JOBS``；enabled / max_attempts 为 ``NONE``。
    """
    if _NAME_RE.fullmatch(name) is None:
        raise JobRegistryError(f"非法任务名 {name!r}")
    if _SETTINGS_PREFIX_RE.fullmatch(settings_prefix) is None:
        raise JobRegistryError(
            f"非法 settings_prefix {settings_prefix!r}：必须匹配 "
            r"^[a-z][a-z0-9_]*$（单个 group 段，不含点）"
        )
    prefix = f"{settings_prefix}.{_flat_job_name(name)}"
    return (
        SettingDescriptor(
            key=f"{prefix}_enabled",
            type=SettingType.BOOL,
            default=enabled,
            description=f"{name} 是否启用定时入队",
            on_change=OnChange.NONE,
        ),
        SettingDescriptor(
            key=f"{prefix}_hour",
            type=SettingType.INT,
            default=hour,
            minimum=0,
            maximum=23,
            on_change=OnChange.RESCHEDULE_JOBS,
            description=f"{name} 定时入队的小时（调度器时区）",
            notes=_CRON_TIME_NOTES,
        ),
        SettingDescriptor(
            key=f"{prefix}_minute",
            type=SettingType.INT,
            default=minute,
            minimum=0,
            maximum=59,
            on_change=OnChange.RESCHEDULE_JOBS,
            description=f"{name} 定时入队的分钟（调度器时区）",
            notes=_CRON_TIME_NOTES,
        ),
        SettingDescriptor(
            key=f"{prefix}_max_attempts",
            type=SettingType.INT,
            default=max_attempts,
            minimum=1,
            maximum=20,
            on_change=OnChange.NONE,
            description=f"{name} 的最大尝试次数",
        ),
    )


def interval_job_descriptors(
    name: str,
    *,
    interval_seconds: int,
    max_attempts: int = 3,
    enabled: bool = True,
    settings_prefix: str = "jobs",
) -> tuple[SettingDescriptor, ...]:
    """生成 ``<settings_prefix>.<flat>_enabled`` / ``_interval_seconds`` / ``_max_attempts``。

    ``settings_prefix`` 默认 ``jobs``，须为单个 group 段（``^[a-z][a-z0-9_]*$``，不含点），
    以便键恰好 ``group.name``。``flat`` 把任务名里的 ``.`` 换成 ``_``。
    ``interval_seconds`` 的 ``on_change`` 为 ``RESCHEDULE_JOBS``；enabled / max_attempts 为 ``NONE``。
    """
    if _NAME_RE.fullmatch(name) is None:
        raise JobRegistryError(f"非法任务名 {name!r}")
    if _SETTINGS_PREFIX_RE.fullmatch(settings_prefix) is None:
        raise JobRegistryError(
            f"非法 settings_prefix {settings_prefix!r}：必须匹配 "
            r"^[a-z][a-z0-9_]*$（单个 group 段，不含点）"
        )
    prefix = f"{settings_prefix}.{_flat_job_name(name)}"
    return (
        SettingDescriptor(
            key=f"{prefix}_enabled",
            type=SettingType.BOOL,
            default=enabled,
            description=f"{name} 是否启用定时入队",
            on_change=OnChange.NONE,
        ),
        SettingDescriptor(
            key=f"{prefix}_interval_seconds",
            type=SettingType.INT,
            default=interval_seconds,
            minimum=1,
            maximum=86400,
            on_change=OnChange.RESCHEDULE_JOBS,
            description=f"{name} 定时入队的间隔（秒）",
            notes=_INTERVAL_NOTES,
        ),
        SettingDescriptor(
            key=f"{prefix}_max_attempts",
            type=SettingType.INT,
            default=max_attempts,
            minimum=1,
            maximum=20,
            on_change=OnChange.NONE,
            description=f"{name} 的最大尝试次数",
        ),
    )
