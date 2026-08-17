"""contacts.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="contacts.phone_suffix_digits",
        type=SettingType.INT,
        default=8,
        minimum=4,
        maximum=20,
        description="电话号码后缀匹配使用的位数",
        notes="已有索引不会因改此项自动重建",
    ),
)


@dataclass(frozen=True, slots=True)
class ContactSettings:
    phone_suffix_digits: int

    @classmethod
    def from_values(cls, values: SettingValues) -> ContactSettings:
        return cls(phone_suffix_digits=values.integer("contacts.phone_suffix_digits"))


for _descriptor in DESCRIPTORS:
    register(_descriptor)
