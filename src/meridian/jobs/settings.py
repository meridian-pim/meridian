"""jobs.* 与 scheduler.* 运行时配置。

计划文档写 ``jobs.occurrence_window.hour``；拍平成两段键，使每个 key 恰好 ``group.name``。
定时任务的 enabled / hour / minute / max_attempts 由 ``cron_job_descriptors`` 生成。
"""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from meridian.core.errors import InvalidSettingError
from meridian.core.job_registry import (
    MAX_JOB_WORKER_CONCURRENCY,
    cron_job_descriptors,
    interval_job_descriptors,
)
from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValue,
    SettingValues,
    register,
)

OCCURRENCE_CRON = cron_job_descriptors("occurrence_window", hour=3, minute=17)
CLEANUP_CRON = cron_job_descriptors("cleanup", hour=4, minute=17)
HIGHLIGHTS_CRON = cron_job_descriptors("highlights", hour=2, minute=17)
EXTERNAL_SYNC_DISPATCH = interval_job_descriptors("external_sync.dispatch", interval_seconds=60)

WORKER_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="jobs.worker_poll_seconds",
        type=SettingType.INT,
        default=2,
        minimum=1,
        maximum=60,
        on_change=OnChange.NONE,
        description="worker 领取循环的轮询间隔（秒）",
        notes="下一拍 poll 即按新值休眠；不必 --apply。",
    ),
    SettingDescriptor(
        key="jobs.worker_concurrency",
        type=SettingType.INT,
        default=MAX_JOB_WORKER_CONCURRENCY,
        minimum=1,
        maximum=MAX_JOB_WORKER_CONCURRENCY,
        on_change=OnChange.NONE,
        description="本进程同时执行的任务数上限",
        notes="下一拍 poll 即按新值领取；不必 --apply。",
    ),
    SettingDescriptor(
        key="jobs.default_timeout_seconds",
        type=SettingType.INT,
        default=3600,
        minimum=1,
        maximum=604800,
        on_change=OnChange.NONE,
        description="未声明超时时非并行任务的默认时限（秒）",
        notes="并行任务未声明 timeout_seconds 时不设时限；非并行任务使用本值。",
    ),
    SettingDescriptor(
        key="jobs.heartbeat_stale_seconds",
        type=SettingType.INT,
        default=60,
        minimum=5,
        maximum=3600,
        on_change=OnChange.NONE,
        description="超过此时长未心跳的 running 视为僵尸",
        notes="启动 reaper 与心跳间隔都读此键；下一拍即生效。",
    ),
    SettingDescriptor(
        key="jobs.shutdown_grace_seconds",
        type=SettingType.INT,
        default=30,
        minimum=1,
        maximum=600,
        on_change=OnChange.NONE,
        description="停机时等待在飞任务结束的宽限（秒）",
        notes="下次 stop() 读快照；不必 --apply。",
    ),
    SettingDescriptor(
        key="jobs.reaper_interval_seconds",
        type=SettingType.INT,
        default=30,
        minimum=1,
        maximum=3600,
        on_change=OnChange.NONE,
        description="周期回收他进程僵尸 run 的间隔（秒）",
        notes="下一拍 reaper 即按新值休眠；启动时也会 reap。不必 --apply。",
    ),
    SettingDescriptor(
        key="jobs.lock_retry_seconds",
        type=SettingType.INT,
        default=5,
        minimum=1,
        maximum=600,
        on_change=OnChange.NONE,
        description="concurrency_key 未抢到时回队的延迟（秒）",
        notes="执行期 advisory lock 未抢到则 run 记 skipped、attempts 不消耗。不必 --apply。",
    ),
)

JOB_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    *OCCURRENCE_CRON,
    *CLEANUP_CRON,
    *HIGHLIGHTS_CRON,
    *EXTERNAL_SYNC_DISPATCH,
    *WORKER_DESCRIPTORS,
)


def _validate_scheduler_tzid(value: SettingValue) -> None:
    if not isinstance(value, str):
        raise InvalidSettingError("scheduler.tzid 必须是 IANA 时区名")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidSettingError(f"scheduler.tzid 不是合法的 IANA 时区: {value!r}") from exc


SCHEDULER_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="scheduler.enabled",
        type=SettingType.BOOL,
        default=True,
        on_change=OnChange.REBUILD_SCHEDULER,
        description="是否在本进程启动 APScheduler",
        notes="热重建本进程 APScheduler；多 worker 只改本进程。还须本进程 env SCHEDULER_ENABLED 为真。",
    ),
    SettingDescriptor(
        key="scheduler.tzid",
        type=SettingType.STR,
        default="UTC",
        on_change=OnChange.REBUILD_SCHEDULER,
        description="APScheduler 使用的 IANA 时区",
        notes="热重建本进程 APScheduler；多 worker 只改本进程。",
        validator=_validate_scheduler_tzid,
    ),
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (*JOB_DESCRIPTORS, *SCHEDULER_DESCRIPTORS)


@dataclass(frozen=True, slots=True)
class JobSettings:
    occurrence_window_enabled: bool
    occurrence_window_hour: int
    occurrence_window_minute: int
    occurrence_window_max_attempts: int
    cleanup_enabled: bool
    cleanup_hour: int
    cleanup_minute: int
    cleanup_max_attempts: int
    highlights_enabled: bool
    highlights_hour: int
    highlights_minute: int
    highlights_max_attempts: int
    external_sync_dispatch_enabled: bool
    external_sync_dispatch_interval_seconds: int
    external_sync_dispatch_max_attempts: int
    worker_poll_seconds: int
    worker_concurrency: int
    default_timeout_seconds: int
    heartbeat_stale_seconds: int
    shutdown_grace_seconds: int
    reaper_interval_seconds: int
    lock_retry_seconds: int

    @classmethod
    def from_values(cls, values: SettingValues) -> JobSettings:
        return cls(
            occurrence_window_enabled=values.boolean("jobs.occurrence_window_enabled"),
            occurrence_window_hour=values.integer("jobs.occurrence_window_hour"),
            occurrence_window_minute=values.integer("jobs.occurrence_window_minute"),
            occurrence_window_max_attempts=values.integer("jobs.occurrence_window_max_attempts"),
            cleanup_enabled=values.boolean("jobs.cleanup_enabled"),
            cleanup_hour=values.integer("jobs.cleanup_hour"),
            cleanup_minute=values.integer("jobs.cleanup_minute"),
            cleanup_max_attempts=values.integer("jobs.cleanup_max_attempts"),
            highlights_enabled=values.boolean("jobs.highlights_enabled"),
            highlights_hour=values.integer("jobs.highlights_hour"),
            highlights_minute=values.integer("jobs.highlights_minute"),
            highlights_max_attempts=values.integer("jobs.highlights_max_attempts"),
            external_sync_dispatch_enabled=values.boolean("jobs.external_sync_dispatch_enabled"),
            external_sync_dispatch_interval_seconds=values.integer(
                "jobs.external_sync_dispatch_interval_seconds"
            ),
            external_sync_dispatch_max_attempts=values.integer(
                "jobs.external_sync_dispatch_max_attempts"
            ),
            worker_poll_seconds=values.integer("jobs.worker_poll_seconds"),
            worker_concurrency=values.integer("jobs.worker_concurrency"),
            default_timeout_seconds=values.integer("jobs.default_timeout_seconds"),
            heartbeat_stale_seconds=values.integer("jobs.heartbeat_stale_seconds"),
            shutdown_grace_seconds=values.integer("jobs.shutdown_grace_seconds"),
            reaper_interval_seconds=values.integer("jobs.reaper_interval_seconds"),
            lock_retry_seconds=values.integer("jobs.lock_retry_seconds"),
        )


@dataclass(frozen=True, slots=True)
class SchedulerSettings:
    enabled: bool
    tzid: str

    @classmethod
    def from_values(cls, values: SettingValues) -> SchedulerSettings:
        return cls(
            enabled=values.boolean("scheduler.enabled"),
            tzid=values.text("scheduler.tzid"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
