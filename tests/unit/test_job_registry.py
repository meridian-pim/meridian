"""任务注册表：登记、查询、重复 name、hidden、cron 旋钮键名与 prefix。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidJobError, JobConflictError, UnknownJobError
from meridian.core.job_registry import (
    JobDescriptor,
    JobRegistry,
    JobRegistryError,
    cron_job_descriptors,
    interval_job_descriptors,
    resolve_concurrency_key,
)
from meridian.core.settings_registry import OnChange, SettingType

pytestmark = pytest.mark.unit


def _job(
    name: str = "cleanup",
    *,
    default_cron: str | None = "17 4 * * *",
    hidden: bool = False,
) -> JobDescriptor:
    return JobDescriptor(
        name=name,
        title=name,
        description="测试任务",
        default_cron=default_cron,
        hidden=hidden,
    )


def test_isolated_registry_register_get_descriptors_scheduled() -> None:
    registry = JobRegistry()
    cleanup = _job("cleanup", default_cron="17 4 * * *")
    restart = _job("system.restart", default_cron=None)
    registry.register(restart)
    registry.register(cleanup)

    assert registry.get("cleanup") is cleanup
    assert registry.get("system.restart") is restart
    assert registry.descriptors() == (cleanup, restart)
    assert registry.scheduled() == (cleanup,)


def test_register_rejects_illegal_name() -> None:
    registry = JobRegistry()
    for name in ("", "Cleanup", "1foo", ".hidden", "system.", "system..restart", "foo-bar"):
        with pytest.raises(JobRegistryError):
            registry.register(_job(name))


def test_duplicate_name_raises() -> None:
    registry = JobRegistry()
    registry.register(_job("cleanup"))
    with pytest.raises(JobRegistryError, match="重复登记"):
        registry.register(_job("cleanup", default_cron=None))


def test_get_unknown_raises_unknown_job_error() -> None:
    registry = JobRegistry()
    with pytest.raises(UnknownJobError, match="未知任务 missing") as exc_info:
        registry.get("missing")
    assert exc_info.value.code == "unknown_job"


def test_hidden_jobs_excluded_from_descriptors_but_scheduled_if_cron() -> None:
    registry = JobRegistry()
    visible = _job("visible.task", default_cron="0 1 * * *")
    hidden_cron = _job("hidden.cron", default_cron="0 2 * * *", hidden=True)
    hidden_manual = _job("hidden.manual", default_cron=None, hidden=True)
    registry.register(visible)
    registry.register(hidden_cron)
    registry.register(hidden_manual)

    assert registry.descriptors() == (visible,)
    assert registry.descriptors(include_hidden=True) == (hidden_cron, hidden_manual, visible)
    assert registry.scheduled() == (hidden_cron, visible)


def test_cron_job_descriptors_custom_settings_prefix() -> None:
    ops = cron_job_descriptors("system.restart", hour=1, minute=2, settings_prefix="ops")
    assert tuple(item.key for item in ops) == (
        "ops.system_restart_enabled",
        "ops.system_restart_hour",
        "ops.system_restart_minute",
        "ops.system_restart_max_attempts",
    )
    default = cron_job_descriptors("system.restart", hour=1, minute=2)
    assert tuple(item.key for item in default) == (
        "jobs.system_restart_enabled",
        "jobs.system_restart_hour",
        "jobs.system_restart_minute",
        "jobs.system_restart_max_attempts",
    )


def test_cron_job_descriptors_rejects_invalid_settings_prefix() -> None:
    for prefix in ("", "jobs.extra", "Jobs", "1foo"):
        with pytest.raises(JobRegistryError):
            cron_job_descriptors("cleanup", hour=0, minute=0, settings_prefix=prefix)


def test_cron_job_descriptors_key_names_and_on_change() -> None:
    descriptors = cron_job_descriptors("occurrence_window", hour=3, minute=17)
    assert tuple(item.key for item in descriptors) == (
        "jobs.occurrence_window_enabled",
        "jobs.occurrence_window_hour",
        "jobs.occurrence_window_minute",
        "jobs.occurrence_window_max_attempts",
    )
    enabled, hour, minute, attempts = descriptors
    assert enabled.type is SettingType.BOOL
    assert enabled.default is True
    assert enabled.on_change is OnChange.NONE
    assert hour.default == 3 and hour.minimum == 0 and hour.maximum == 23
    assert hour.on_change is OnChange.RESCHEDULE_JOBS
    assert minute.default == 17 and minute.minimum == 0 and minute.maximum == 59
    assert minute.on_change is OnChange.RESCHEDULE_JOBS
    assert attempts.default == 3 and attempts.minimum == 1 and attempts.maximum == 20
    assert attempts.on_change is OnChange.NONE

    dotted = cron_job_descriptors(
        "system.restart",
        hour=0,
        minute=0,
        max_attempts=1,
        enabled=False,
    )
    assert tuple(item.key for item in dotted) == (
        "jobs.system_restart_enabled",
        "jobs.system_restart_hour",
        "jobs.system_restart_minute",
        "jobs.system_restart_max_attempts",
    )
    assert dotted[0].default is False
    assert dotted[3].default == 1


def test_job_error_codes() -> None:
    assert UnknownJobError("x").code == "unknown_job"
    assert JobConflictError("x").code == "job_conflict"
    assert InvalidJobError("x").code == "invalid_job"


def test_register_rejects_cron_and_interval() -> None:
    registry = JobRegistry()
    with pytest.raises(JobRegistryError, match="不能同时"):
        registry.register(
            JobDescriptor(
                name="both.sched",
                title="both",
                description="测试任务",
                default_cron="0 1 * * *",
                default_interval_seconds=60,
            )
        )


def test_register_rejects_interval_below_one() -> None:
    registry = JobRegistry()
    with pytest.raises(JobRegistryError, match="default_interval_seconds"):
        registry.register(
            JobDescriptor(
                name="interval.bad",
                title="bad",
                description="测试任务",
                default_interval_seconds=0,
            )
        )


def test_interval_scheduled_includes_hidden_and_scheduled_excludes_interval_only() -> None:
    registry = JobRegistry()
    cron = JobDescriptor(
        name="cron.job",
        title="cron",
        description="测试任务",
        default_cron="0 1 * * *",
    )
    interval = JobDescriptor(
        name="interval.job",
        title="interval",
        description="测试任务",
        default_interval_seconds=60,
    )
    hidden_interval = JobDescriptor(
        name="hidden.interval",
        title="hidden interval",
        description="测试任务",
        default_interval_seconds=30,
        hidden=True,
    )
    hidden_cron = JobDescriptor(
        name="hidden.cron",
        title="hidden cron",
        description="测试任务",
        default_cron="0 2 * * *",
        hidden=True,
    )
    registry.register(cron)
    registry.register(interval)
    registry.register(hidden_interval)
    registry.register(hidden_cron)

    assert registry.descriptors() == (cron, interval)
    assert registry.scheduled() == (cron, hidden_cron)
    assert registry.interval_scheduled() == (hidden_interval, interval)
    assert interval not in registry.scheduled()
    assert hidden_interval not in registry.scheduled()


def test_interval_job_descriptors_key_names_and_on_change() -> None:
    descriptors = interval_job_descriptors("external_sync", interval_seconds=3600)
    assert tuple(item.key for item in descriptors) == (
        "jobs.external_sync_enabled",
        "jobs.external_sync_interval_seconds",
        "jobs.external_sync_max_attempts",
    )
    enabled, interval, attempts = descriptors
    assert enabled.type is SettingType.BOOL
    assert enabled.default is True
    assert enabled.on_change is OnChange.NONE
    assert interval.type is SettingType.INT
    assert interval.default == 3600
    assert interval.minimum == 1
    assert interval.maximum == 86400
    assert interval.on_change is OnChange.RESCHEDULE_JOBS
    assert attempts.default == 3 and attempts.minimum == 1 and attempts.maximum == 20
    assert attempts.on_change is OnChange.NONE

    dotted = interval_job_descriptors(
        "external_sync.dispatch",
        interval_seconds=60,
        max_attempts=1,
        enabled=False,
        settings_prefix="ops",
    )
    assert tuple(item.key for item in dotted) == (
        "ops.external_sync_dispatch_enabled",
        "ops.external_sync_dispatch_interval_seconds",
        "ops.external_sync_dispatch_max_attempts",
    )
    assert dotted[0].default is False
    assert dotted[1].default == 60
    assert dotted[2].default == 1


def test_interval_job_descriptors_rejects_invalid_settings_prefix() -> None:
    for prefix in ("", "jobs.extra", "Jobs", "1foo"):
        with pytest.raises(JobRegistryError):
            interval_job_descriptors("cleanup", interval_seconds=60, settings_prefix=prefix)


def test_resolve_concurrency_key_base_and_payload_fields() -> None:
    base = JobDescriptor(
        name="external_sync",
        title="sync",
        description="测试任务",
        concurrency_key="external_sync",
    )
    assert resolve_concurrency_key(base) == "external_sync"
    assert resolve_concurrency_key(base, {"source_id": 42}) == "external_sync"

    keyed = JobDescriptor(
        name="external_sync.dispatch",
        title="dispatch",
        description="测试任务",
        concurrency_key="external_sync",
        concurrency_key_payload_fields=("source_id",),
    )
    assert resolve_concurrency_key(keyed, {"source_id": 42}) == "external_sync:42"
    assert resolve_concurrency_key(keyed, {}) == "external_sync:"
    assert resolve_concurrency_key(keyed, None) == "external_sync:"
    assert resolve_concurrency_key(keyed, {"source_id": None}) == "external_sync:"

    named = JobDescriptor(name="cleanup", title="cleanup", description="测试任务")
    assert resolve_concurrency_key(named) == "cleanup"

    reserved = JobDescriptor(
        name="demo.job",
        title="demo",
        description="测试任务",
        concurrency_key="demo",
        concurrency_key_payload_fields=("_trigger", "source_id"),
    )
    assert resolve_concurrency_key(reserved, {"_trigger": "cron", "source_id": 1}) == "demo::1"


def test_register_rejects_schedule_interval_with_cron_keys() -> None:
    registry = JobRegistry()
    with pytest.raises(JobRegistryError, match="schedule"):
        registry.register(
            JobDescriptor(
                name="plugin.probe.bad",
                title="bad",
                description="测试任务",
                default_cron="0 0 * * *",
                schedule_hour_key="h",
                schedule_interval_key="i",
            )
        )


def test_register_rejects_schedule_keys_without_matching_default() -> None:
    registry = JobRegistry()
    with pytest.raises(JobRegistryError, match="schedule_hour_key"):
        registry.register(
            JobDescriptor(
                name="plugin.probe.bad",
                title="bad",
                description="测试任务",
                schedule_hour_key="h",
            )
        )
    with pytest.raises(JobRegistryError, match="schedule_minute_key"):
        registry.register(
            JobDescriptor(
                name="plugin.probe.bad",
                title="bad",
                description="测试任务",
                schedule_minute_key="m",
            )
        )
    with pytest.raises(JobRegistryError, match="schedule_interval_key"):
        registry.register(
            JobDescriptor(
                name="plugin.probe.bad",
                title="bad",
                description="测试任务",
                schedule_interval_key="i",
            )
        )


def test_register_rejects_invalid_schedule_key_shape() -> None:
    registry = JobRegistry()
    with pytest.raises(JobRegistryError, match="schedule key"):
        registry.register(
            JobDescriptor(
                name="plugin.probe.bad",
                title="bad",
                description="测试任务",
                default_cron="0 0 * * *",
                schedule_hour_key="bad.key",
            )
        )
