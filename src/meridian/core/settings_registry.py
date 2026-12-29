"""Tier 2 运行时配置注册表。

本模块只覆盖产品行为（保留天数、展开窗口、限流等），不含启动期不变量。
每个拥有配置的模块在自己的 ``settings.py`` 里声明描述符，并在 import 时
``register``；显式 import 列表在 ``domain.app_settings.runtime``，禁止扫盘。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Literal, assert_never

from meridian.core.errors import InvalidSettingError, UnknownSettingError
from meridian.core.logging import get_logger

log = get_logger(__name__)

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")

_BOOL_TRUE = frozenset({"true", "1", "yes", "on"})
_BOOL_FALSE = frozenset({"false", "0", "no", "off"})

# 遗留 env / bootstrap，不进注册表。``get()`` 会把传入键 lower-case，
# 因此 SCREAMING_SNAKE 也能对上。
TIER1_KEYS: frozenset[str] = frozenset(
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


class SettingType(StrEnum):
    BOOL = "bool"
    INT = "int"
    STR = "str"
    JSON = "json"
    COLLECTION = "collection"
    COLLECTION_LIST = "collection_list"


class OnChange(StrEnum):
    NONE = "none"
    RESCHEDULE_JOBS = "reschedule_jobs"
    RESET_RATE_LIMITER = "reset_rate_limiter"
    REINDEX_OCCURRENCES = "reindex_occurrences"
    RUN_CLEANUP = "run_cleanup"
    REGENERATE_HIGHLIGHTS = "regenerate_highlights"
    RECONFIGURE_LOGGING = "reconfigure_logging"
    REBUILD_SCHEDULER = "rebuild_scheduler"


SettingValue = bool | int | str | dict[str, Any] | list[Any]
CrossValidator = Callable[[Mapping[str, SettingValue]], None]


class SettingsRegistryError(RuntimeError):
    """描述符登记本身出错：重复 key、非法 key 形状、默认值不合法。导入期就该炸。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingDescriptor:
    key: str
    type: SettingType
    default: SettingValue
    description: str
    on_change: OnChange = OnChange.NONE
    minimum: int | None = None
    maximum: int | None = None
    collection_kind: Literal["calendar", "addressbook"] | None = None
    collection_writable_only: bool = False
    visible_when_key: str | None = None
    visible_when_equals: bool | int | str | None = None
    choices: tuple[str, ...] | None = None
    validator: Callable[[SettingValue], None] | None = None
    notes: str = ""
    restart_required: bool = False
    secret: bool = False

    @property
    def takes_effect_immediately(self) -> bool:
        """无需 on_change 动作、也不必重启即可被下一次读取看到。"""
        return self.on_change is OnChange.NONE and not self.restart_required


def _normalize_lookup(key: str) -> str:
    return key.strip().lower().replace("-", "_")


def _descriptor_identity(descriptor: SettingDescriptor) -> tuple[object, ...]:
    # validator 是 callable，默认 __eq__ 会因函数身份失败；description / notes
    # 也不参与「是否同一项」的判断。模块被测试反复 import 时，只要这些字段
    # 一致就视为重复登记且无害。
    return (
        descriptor.key,
        descriptor.type,
        descriptor.default,
        descriptor.on_change,
        descriptor.minimum,
        descriptor.maximum,
        descriptor.collection_kind,
        descriptor.collection_writable_only,
        descriptor.visible_when_key,
        descriptor.visible_when_equals,
        descriptor.choices,
        descriptor.restart_required,
        descriptor.secret,
    )


def validate_setting_descriptor(descriptor: SettingDescriptor) -> None:
    """校验描述符字段一致性。插件注册通道复用。"""
    if descriptor.type in (SettingType.COLLECTION, SettingType.COLLECTION_LIST):
        if descriptor.collection_kind not in ("calendar", "addressbook"):
            raise SettingsRegistryError(
                f"{descriptor.key} 集合类型必须指定 collection_kind 为 calendar 或 addressbook"
            )
        if descriptor.choices is not None:
            raise SettingsRegistryError(f"{descriptor.key} COLLECTION 类型不能设 choices")
    else:
        if descriptor.collection_kind is not None:
            raise SettingsRegistryError(f"{descriptor.key} 只有集合类型才能设 collection_kind")
        if descriptor.collection_writable_only:
            raise SettingsRegistryError(
                f"{descriptor.key} 只有集合类型才能设 collection_writable_only"
            )
    if descriptor.secret and descriptor.type is not SettingType.STR:
        raise SettingsRegistryError(f"{descriptor.key} 只有 STR 类型才能设 secret=True")
    visible_key_set = descriptor.visible_when_key is not None
    visible_value_set = descriptor.visible_when_equals is not None
    if visible_key_set != visible_value_set:
        raise SettingsRegistryError(
            f"{descriptor.key} 的 visible_when_key 和 visible_when_equals 必须同时设置或同时不设置"
        )
    if descriptor.visible_when_equals is not None and not isinstance(
        descriptor.visible_when_equals, (bool, int, str)
    ):
        raise SettingsRegistryError(
            f"{descriptor.key} 的 visible_when_equals 必须是 bool、int 或 str"
        )


def _default_has_canonical_type(descriptor: SettingDescriptor) -> bool:
    value = descriptor.default
    if descriptor.type is SettingType.BOOL:
        return isinstance(value, bool)
    if descriptor.type is SettingType.INT:
        return isinstance(value, int) and not isinstance(value, bool)
    if descriptor.type is SettingType.COLLECTION:
        return isinstance(value, int) and not isinstance(value, bool)
    if descriptor.type is SettingType.COLLECTION_LIST:
        return isinstance(value, list) and all(
            isinstance(item, int) and not isinstance(item, bool) for item in value
        )
    if descriptor.type is SettingType.STR:
        return isinstance(value, str)
    return isinstance(value, (dict, list))


def _coerce_bool(key: str, raw: object) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        token = raw.strip().casefold()
        if token in _BOOL_TRUE:
            return True
        if token in _BOOL_FALSE:
            return False
        raise InvalidSettingError(f"{key} 需要布尔值，无法解析 {raw!r}")
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    raise InvalidSettingError(f"{key} 需要布尔值，无法解析 {raw!r}")


def _coerce_int(descriptor: SettingDescriptor, raw: object) -> int:
    key = descriptor.key
    # ``isinstance(True, int)`` 为 True，必须先拒绝布尔。
    if isinstance(raw, bool):
        raise InvalidSettingError(f"{key} 需要整数，布尔值不被接受")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise InvalidSettingError(f"{key} 需要整数，无法解析 {raw!r}") from exc
    else:
        raise InvalidSettingError(f"{key} 需要整数，无法解析 {raw!r}")
    if descriptor.minimum is not None and value < descriptor.minimum:
        raise InvalidSettingError(f"{key} 不得小于 {descriptor.minimum}，得到 {value}")
    if descriptor.maximum is not None and value > descriptor.maximum:
        raise InvalidSettingError(f"{key} 不得大于 {descriptor.maximum}，得到 {value}")
    return value


def _coerce_collection(descriptor: SettingDescriptor, raw: object) -> int:
    key = descriptor.key
    # 集合类型存的是 collection id，必须是整数；0 表示未设置。
    if isinstance(raw, bool):
        raise InvalidSettingError(f"{key} 需要整数，布尔值不被接受")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise InvalidSettingError(f"{key} 需要整数，无法解析 {raw!r}") from exc
    else:
        raise InvalidSettingError(f"{key} 需要整数，无法解析 {raw!r}")
    return value


def _coerce_collection_list(descriptor: SettingDescriptor, raw: object) -> list[int]:
    key = descriptor.key
    if not isinstance(raw, list):
        raise InvalidSettingError(f"{key} 需要集合 ID 数组")
    values: list[int] = []
    seen: set[int] = set()
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise InvalidSettingError(f"{key} 中的集合 ID 必须是正整数")
        if item in seen:
            raise InvalidSettingError(f"{key} 中的集合 ID 不得重复：{item}")
        seen.add(item)
        values.append(item)
    return values


def _coerce_str(descriptor: SettingDescriptor, raw: object) -> str:
    key = descriptor.key
    if not isinstance(raw, str):
        raise InvalidSettingError(f"{key} 需要字符串，无法解析 {raw!r}")
    value = raw.strip()
    if descriptor.choices is not None and value not in descriptor.choices:
        allowed = "、".join(descriptor.choices)
        raise InvalidSettingError(f"{key} 必须是 {allowed} 之一，得到 {value!r}")
    return value


def _coerce_json(key: str, raw: object) -> dict[str, Any] | list[Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            parsed: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InvalidSettingError(f"{key} 需要 JSON 对象或数组，无法解析 {raw!r}") from exc
        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, list):
            return parsed
        raise InvalidSettingError(f"{key} 需要 JSON 对象或数组，得到 {type(parsed).__name__}")
    raise InvalidSettingError(f"{key} 需要 JSON 对象或数组，无法解析 {raw!r}")


def _coerce_value(descriptor: SettingDescriptor, raw: object) -> SettingValue:
    if descriptor.type is SettingType.BOOL:
        coerced: SettingValue = _coerce_bool(descriptor.key, raw)
    elif descriptor.type is SettingType.INT:
        coerced = _coerce_int(descriptor, raw)
    elif descriptor.type is SettingType.COLLECTION:
        coerced = _coerce_collection(descriptor, raw)
    elif descriptor.type is SettingType.COLLECTION_LIST:
        coerced = _coerce_collection_list(descriptor, raw)
    elif descriptor.type is SettingType.STR:
        coerced = _coerce_str(descriptor, raw)
    elif descriptor.type is SettingType.JSON:
        coerced = _coerce_json(descriptor.key, raw)
    else:
        assert_never(descriptor.type)
    if descriptor.validator is not None:
        descriptor.validator(coerced)
    return coerced


def coerce_descriptor(descriptor: SettingDescriptor, raw: object) -> SettingValue:
    """不经过主 ``REGISTRY`` 校验一条描述符（插件设置通道用）。"""
    try:
        return _coerce_value(descriptor, raw)
    except InvalidSettingError as exc:
        # 批量保存只回传已登记字段键，表单无需解析错误文案或回显输入。
        exc.detail["field"] = descriptor.key
        raise


@dataclass(frozen=True, slots=True)
class SettingValues:
    """合并后的配置快照（描述符默认值 + 库里覆盖的键）。"""

    raw: Mapping[str, SettingValue]

    def boolean(self, key: str) -> bool:
        value = self._lookup(key)
        if isinstance(value, bool):
            return value
        raise InvalidSettingError(f"{key} 的值不是布尔")

    def integer(self, key: str) -> int:
        value = self._lookup(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise InvalidSettingError(f"{key} 的值不是整数")

    def text(self, key: str) -> str:
        value = self._lookup(key)
        if isinstance(value, str):
            return value
        raise InvalidSettingError(f"{key} 的值不是字符串")

    def json(self, key: str) -> dict[str, Any] | list[Any]:
        value = self._lookup(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return value
        raise InvalidSettingError(f"{key} 的值不是 JSON 对象或数组")

    def _lookup(self, key: str) -> SettingValue:
        try:
            return self.raw[key]
        except KeyError:
            raise UnknownSettingError(f"未知配置项 {key}") from None


class SettingsRegistry:
    """可构造独立实例，便于单元测试不污染进程单例。"""

    def __init__(self) -> None:
        self._descriptors: dict[str, SettingDescriptor] = {}
        self._cross_validators: list[CrossValidator] = []

    def register(self, descriptor: SettingDescriptor) -> None:
        if _KEY_RE.fullmatch(descriptor.key) is None:
            raise SettingsRegistryError(f"非法配置键 {descriptor.key!r}：必须恰好一段 group.name")
        existing = self._descriptors.get(descriptor.key)
        if existing is not None:
            # 测试里模块可能被反复 import。SettingDescriptor.validator 是
            # callable，默认 __eq__ 会因函数身份失败；因此只比较
            # (key, type, default, on_change, minimum, maximum, choices,
            # restart_required)。这些字段一致则视为同一项并静默返回，
            # 即使 description / notes / validator 不同。
            if _descriptor_identity(existing) == _descriptor_identity(descriptor):
                return
            raise SettingsRegistryError(f"重复登记配置项 {descriptor.key}")
        validate_setting_descriptor(descriptor)
        if (
            descriptor.minimum is not None or descriptor.maximum is not None
        ) and descriptor.type is not SettingType.INT:
            raise SettingsRegistryError(f"{descriptor.key} 只有 INT 才能设 minimum/maximum")
        if (
            descriptor.minimum is not None
            and descriptor.maximum is not None
            and descriptor.minimum > descriptor.maximum
        ):
            raise SettingsRegistryError(f"{descriptor.key} 的 minimum 大于 maximum")
        if descriptor.choices is not None and descriptor.type is not SettingType.STR:
            raise SettingsRegistryError(f"{descriptor.key} 只有 STR 才能设 choices")
        if not _default_has_canonical_type(descriptor):
            raise SettingsRegistryError(
                f"描述符 {descriptor.key} 的默认值类型与 {descriptor.type} 不符"
            )
        try:
            _coerce_value(descriptor, descriptor.default)
        except InvalidSettingError as exc:
            raise SettingsRegistryError(f"描述符 {descriptor.key} 的默认值不合法: {exc}") from exc
        self._descriptors[descriptor.key] = descriptor

    def register_cross_validator(self, fn: CrossValidator) -> None:
        if any(existing is fn for existing in self._cross_validators):
            return
        self._cross_validators.append(fn)

    def get(self, key: str) -> SettingDescriptor:
        canonical = _normalize_lookup(key)
        descriptor = self._descriptors.get(canonical)
        if descriptor is not None:
            return descriptor
        if canonical in TIER1_KEYS:
            raise UnknownSettingError(
                f"{key} 是 Tier 1 / bootstrap 配置：改 .env 后重启进程，不进注册表"
            )
        raise UnknownSettingError(f"未知配置项 {key}")

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and _normalize_lookup(key) in self._descriptors

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._descriptors))

    def descriptors(self) -> tuple[SettingDescriptor, ...]:
        return tuple(self._descriptors[key] for key in self.keys())

    def defaults(self) -> dict[str, SettingValue]:
        return {descriptor.key: descriptor.default for descriptor in self.descriptors()}

    def coerce(self, key: str, raw: object) -> SettingValue:
        return _coerce_value(self.get(key), raw)

    def merge(self, stored: Mapping[str, object]) -> SettingValues:
        # 读取路径绝不能把应用打成 500；严格校验属于写路径。
        merged = self.defaults()
        for key, raw in stored.items():
            canonical = _normalize_lookup(key)
            descriptor = self._descriptors.get(canonical)
            if descriptor is None:
                log.warning("meridian.settings.unknown_key", key=key)
                continue
            try:
                merged[canonical] = _coerce_value(descriptor, raw)
            except InvalidSettingError as exc:
                log.warning(
                    "meridian.settings.invalid_value",
                    key=canonical,
                    error=str(exc),
                )
        return SettingValues(raw=MappingProxyType(merged))

    def validate(self, values: Mapping[str, SettingValue]) -> None:
        for fn in self._cross_validators:
            fn(values)


REGISTRY = SettingsRegistry()


def register(descriptor: SettingDescriptor) -> None:
    REGISTRY.register(descriptor)


def register_cross_validator(fn: CrossValidator) -> None:
    REGISTRY.register_cross_validator(fn)
