"""配置注册表：登记、校验、合并回落、RuntimeSettings 镜像。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from meridian.core.errors import InvalidSettingError, UnknownSettingError
from meridian.core.settings_registry import (
    REGISTRY,
    TIER1_KEYS,
    OnChange,
    SettingDescriptor,
    SettingsRegistry,
    SettingsRegistryError,
    SettingType,
    coerce_descriptor,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import (
    capture_boot_restart_values,
    pending_restart_keys,
    reset_boot_restart_values,
)

pytestmark = pytest.mark.unit


def _bool_desc(key: str = "test.flag", *, default: bool = False) -> SettingDescriptor:
    return SettingDescriptor(
        key=key,
        type=SettingType.BOOL,
        default=default,
        description="测试项",
    )


def _int_desc(
    key: str = "test.count",
    *,
    default: int = 1,
    minimum: int | None = None,
    maximum: int | None = None,
) -> SettingDescriptor:
    return SettingDescriptor(
        key=key,
        type=SettingType.INT,
        default=default,
        description="测试项",
        minimum=minimum,
        maximum=maximum,
    )


def test_isolated_registry_register_get_keys_contains_defaults() -> None:
    registry = SettingsRegistry()
    descriptor = _bool_desc()
    registry.register(descriptor)

    assert registry.get("test.flag") is descriptor
    assert registry.keys() == ("test.flag",)
    assert "test.flag" in registry
    assert registry.defaults() == {"test.flag": False}


def test_register_rejects_illegal_key_shape() -> None:
    registry = SettingsRegistry()
    for key in ("foo", "a.b.c", "Foo.bar"):
        with pytest.raises(SettingsRegistryError):
            registry.register(_bool_desc(key))


def test_duplicate_register_same_identity_ok_different_raises() -> None:
    registry = SettingsRegistry()
    first = _int_desc(default=1)
    registry.register(first)
    registry.register(_int_desc(default=1))
    assert registry.get("test.count") is first

    with pytest.raises(SettingsRegistryError):
        registry.register(_int_desc(default=2))


def test_register_rejects_default_below_minimum() -> None:
    registry = SettingsRegistry()
    with pytest.raises(SettingsRegistryError):
        registry.register(_int_desc(default=0, minimum=1))


def test_coerce_bool_and_int() -> None:
    registry = SettingsRegistry()
    registry.register(_bool_desc())
    registry.register(_int_desc())

    assert registry.coerce("test.flag", "TRUE") is True
    assert registry.coerce("test.flag", "off") is False
    assert registry.coerce("test.count", "180") == 180
    with pytest.raises(InvalidSettingError):
        registry.coerce("test.count", True)


def test_coerce_collection() -> None:
    registry = SettingsRegistry()
    registry.register(
        SettingDescriptor(
            key="test.calendar",
            type=SettingType.COLLECTION,
            default=0,
            description="测试日历",
            collection_kind="calendar",
        )
    )

    assert registry.coerce("test.calendar", 5) == 5
    assert registry.coerce("test.calendar", "12") == 12
    assert registry.coerce("test.calendar", 0) == 0
    with pytest.raises(InvalidSettingError):
        registry.coerce("test.calendar", True)
    with pytest.raises(InvalidSettingError):
        registry.coerce("test.calendar", "not-an-int")


def test_register_collection_requires_kind() -> None:
    registry = SettingsRegistry()
    with pytest.raises(SettingsRegistryError):
        registry.register(
            SettingDescriptor(
                key="test.calendar",
                type=SettingType.COLLECTION,
                default=0,
                description="测试日历",
            )
        )


def test_register_int_rejects_collection_kind() -> None:
    registry = SettingsRegistry()
    with pytest.raises(SettingsRegistryError):
        registry.register(
            SettingDescriptor(
                key="test.count",
                type=SettingType.INT,
                default=1,
                description="测试项",
                collection_kind="calendar",
            )
        )


def test_coerce_int_rejects_out_of_range() -> None:
    registry = SettingsRegistry()
    registry.register(_int_desc(default=5, minimum=1, maximum=10))

    with pytest.raises(InvalidSettingError):
        registry.coerce("test.count", 0)
    with pytest.raises(InvalidSettingError):
        registry.coerce("test.count", 11)


def test_get_unknown_and_tier1_keys() -> None:
    with pytest.raises(UnknownSettingError):
        REGISTRY.get("no.such")
    with pytest.raises(UnknownSettingError, match="Tier 1"):
        REGISTRY.get("database_url")
    with pytest.raises(UnknownSettingError, match="Tier 1"):
        REGISTRY.get("DATABASE_URL")


def test_merge_unknown_and_invalid_fall_back_to_defaults() -> None:
    merged = REGISTRY.merge(
        {"occurrence.past_window_days": "not-an-int", "bogus.key": 1},
    )
    assert dict(merged.raw) == REGISTRY.defaults()
    assert merged.integer("occurrence.past_window_days") == 365
    assert "bogus.key" not in merged.raw


def test_validate_rejects_tombstone_shorter_than_journal() -> None:
    with pytest.raises(InvalidSettingError):
        REGISTRY.validate({**REGISTRY.defaults(), "retention.tombstone_days": 30})


def test_validate_accepts_equal_tombstone_and_journal() -> None:
    REGISTRY.validate(
        {
            **REGISTRY.defaults(),
            "retention.tombstone_days": 90,
            "retention.sync_journal_days": 90,
        },
    )


def test_mcp_default_limit_cannot_exceed_max() -> None:
    with pytest.raises(InvalidSettingError):
        REGISTRY.validate({**REGISTRY.defaults(), "mcp.default_limit": 200, "mcp.max_limit": 50})


def test_tier1_keys_are_bootstrap_only() -> None:
    assert (
        frozenset(
            {
                "database_url",
                "app_secret",
                "auto_migrate",
                "restart_strategy",
                "scheduler_enabled",
                "log_level",
                "log_format",
                "db_preflight",
                "meridian_plugins_dir",
                "meridian_plugins_failure_mode",
                "meridian_plugins_safe_mode",
            }
        )
        == TIER1_KEYS
    )
    with pytest.raises(UnknownSettingError, match="Tier 1"):
        REGISTRY.get("restart_strategy")


def test_runtime_settings_defaults_mirror_all_descriptors() -> None:
    runtime = RuntimeSettings.defaults()
    descriptors = REGISTRY.descriptors()
    assert len(descriptors) == 80
    for descriptor in descriptors:
        group, name = descriptor.key.split(".")
        actual = getattr(getattr(runtime, group), name)
        if descriptor.key == "server.dav_base_url":
            assert actual == runtime.server.base_url
            continue
        assert actual == descriptor.default


def test_server_dav_base_url_copies_and_strips() -> None:
    runtime = RuntimeSettings.from_values(
        REGISTRY.merge({"server.dav_base_url": "https://dav.example/"}),
    )
    assert runtime.server.dav_base_url == "https://dav.example"
    assert RuntimeSettings.defaults().server.dav_base_url == "http://localhost:8000"


def test_db_keys_require_restart() -> None:
    pool = REGISTRY.get("db.pool_size")
    assert pool.restart_required is True
    assert pool.takes_effect_immediately is False


def test_scheduler_tzid_rejects_unknown_zone() -> None:
    with pytest.raises(InvalidSettingError):
        REGISTRY.coerce("scheduler.tzid", "Not/AZone")


def test_users_default_tzid_rejects_unknown_zone() -> None:
    with pytest.raises(InvalidSettingError):
        REGISTRY.coerce("users.default_tzid", "Not/AZone")


def test_collections_color_and_slug_validators() -> None:
    with pytest.raises(InvalidSettingError):
        REGISTRY.coerce("collections.default_calendar_color", "blue")
    with pytest.raises(InvalidSettingError):
        REGISTRY.coerce("collections.default_calendar_slug", "Bad Slug")


def test_on_change_and_takes_effect_immediately() -> None:
    past_window = REGISTRY.get("occurrence.past_window_days")
    assert past_window.on_change is OnChange.REINDEX_OCCURRENCES
    assert past_window.takes_effect_immediately is False

    debug_log = REGISTRY.get("dav.debug_log")
    assert debug_log.takes_effect_immediately is True
    assert debug_log.restart_required is False
    assert debug_log.on_change is OnChange.NONE
    assert debug_log.default is False
    assert "日程" in debug_log.description
    assert "联系人" in debug_log.description

    retention = REGISTRY.get("dav.debug_log_retention_days")
    assert retention.on_change is OnChange.RUN_CLEANUP
    assert retention.default == 7

    client_stats = REGISTRY.get("dav.client_stats_retention_days")
    assert client_stats.on_change is OnChange.RUN_CLEANUP
    assert client_stats.default == 90

    sync_runs = REGISTRY.get("sync.run_history_retention_days")
    assert sync_runs.on_change is OnChange.RUN_CLEANUP
    assert sync_runs.default == 90

    logging_level = REGISTRY.get("logging.level")
    assert logging_level.on_change is OnChange.RECONFIGURE_LOGGING
    assert logging_level.takes_effect_immediately is False

    error_log_level = REGISTRY.get("logging.error_log_level")
    assert error_log_level.on_change is OnChange.RECONFIGURE_LOGGING
    assert error_log_level.default == "ERROR"

    error_log_days = REGISTRY.get("retention.error_log_days")
    assert error_log_days.on_change is OnChange.RUN_CLEANUP
    assert error_log_days.default == 90

    scheduler_tzid = REGISTRY.get("scheduler.tzid")
    assert scheduler_tzid.on_change is OnChange.REBUILD_SCHEDULER


def test_pending_restart_keys_diff_from_boot_fingerprint() -> None:
    reset_boot_restart_values()
    runtime = RuntimeSettings.defaults()
    capture_boot_restart_values(runtime)
    assert pending_restart_keys(runtime) == []
    changed = replace(runtime, db=replace(runtime.db, pool_size=10))
    assert pending_restart_keys(changed) == ["db.pool_size"]
    reset_boot_restart_values()
    assert pending_restart_keys(changed) == []


def test_secret_allowed_on_str_only() -> None:
    registry = SettingsRegistry()
    registry.register(
        SettingDescriptor(
            key="test.password",
            type=SettingType.STR,
            default="",
            description="凭据",
            secret=True,
        )
    )
    assert registry.get("test.password").secret is True

    with pytest.raises(SettingsRegistryError):
        registry.register(
            SettingDescriptor(
                key="test.pin",
                type=SettingType.INT,
                default=0,
                description="PIN",
                secret=True,
            )
        )
    with pytest.raises(SettingsRegistryError):
        registry.register(
            SettingDescriptor(
                key="test.calendar",
                type=SettingType.COLLECTION,
                default=0,
                description="日历",
                collection_kind="calendar",
                secret=True,
            )
        )


def test_plugin_validation_identifies_field_without_echoing_url() -> None:
    """批量保存中，插件校验错误只附带出错字段键。"""

    def reject_url(_raw: object) -> None:
        raise InvalidSettingError("地址无效")

    descriptor = SettingDescriptor(
        key="server_url",
        type=SettingType.STR,
        default="",
        description="根地址",
        validator=reject_url,
    )
    with pytest.raises(InvalidSettingError, match="地址无效") as error:
        coerce_descriptor(descriptor, "bad-path")
    assert error.value.detail == {"field": "server_url"}
