"""users.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from meridian.core.errors import InvalidSettingError
from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValue,
    SettingValues,
    register,
)


def _validate_tzid(value: SettingValue) -> None:
    if not isinstance(value, str):
        raise InvalidSettingError("users.default_tzid 必须是 IANA 时区名")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidSettingError(f"users.default_tzid 不是合法的 IANA 时区: {value!r}") from exc


DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="users.default_tzid",
        type=SettingType.STR,
        default="UTC",
        description="新建用户的默认 IANA 时区",
        notes="只是**新建用户**的缺省值；当前使用者自己的时区仍读 ``users.default_tzid`` 列",
        validator=_validate_tzid,
    ),
)


@dataclass(frozen=True, slots=True)
class UserSettings:
    default_tzid: str

    @classmethod
    def from_values(cls, values: SettingValues) -> UserSettings:
        return cls(default_tzid=values.text("users.default_tzid"))


for _descriptor in DESCRIPTORS:
    register(_descriptor)
