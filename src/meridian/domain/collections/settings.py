"""collections.* 运行时配置。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from meridian.core.errors import InvalidSettingError
from meridian.core.ids import is_valid_slug
from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingType,
    SettingValue,
    SettingValues,
    register,
)

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _validate_slug(value: SettingValue) -> None:
    if not isinstance(value, str) or not is_valid_slug(value):
        raise InvalidSettingError(f"不是合法的 collection slug: {value!r}")


def _validate_display_name(value: SettingValue) -> None:
    if not isinstance(value, str) or value == "":
        raise InvalidSettingError("集合显示名不能为空")


def _validate_color(value: SettingValue) -> None:
    if not isinstance(value, str) or _COLOR_RE.fullmatch(value) is None:
        raise InvalidSettingError(f"颜色必须是 #RRGGBB: {value!r}")


DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="collections.default_calendar_slug",
        type=SettingType.STR,
        default="calendar",
        description="新用户默认日历集合的 URL slug",
        notes="slug/name 只影响**新**用户",
        validator=_validate_slug,
    ),
    SettingDescriptor(
        key="collections.default_calendar_name",
        type=SettingType.STR,
        default="Calendar",
        description="新用户默认日历集合的显示名",
        notes="slug/name 只影响**新**用户",
        validator=_validate_display_name,
    ),
    SettingDescriptor(
        key="collections.default_contacts_slug",
        type=SettingType.STR,
        default="contacts",
        description="新用户默认联系人集合的 URL slug",
        notes="slug/name 只影响**新**用户",
        validator=_validate_slug,
    ),
    SettingDescriptor(
        key="collections.default_contacts_name",
        type=SettingType.STR,
        default="Contacts",
        description="新用户默认联系人集合的显示名",
        notes="slug/name 只影响**新**用户",
        validator=_validate_display_name,
    ),
    SettingDescriptor(
        key="collections.default_highlights_slug",
        type=SettingType.STR,
        default="highlights",
        description="新用户 Highlights 集合的 URL slug",
        notes="slug/name 只影响**新**用户；存量用户由每日对账 / reindex --highlights 补建",
        validator=_validate_slug,
    ),
    SettingDescriptor(
        key="collections.default_highlights_name",
        type=SettingType.STR,
        default="Highlights",
        description="新用户 Highlights 集合的显示名",
        notes="slug/name 只影响**新**用户",
        validator=_validate_display_name,
    ),
    SettingDescriptor(
        key="collections.default_calendar_color",
        type=SettingType.STR,
        default="#3178C6",
        description="日历集合缺省颜色（#RRGGBB）",
        notes="只影响 ``color`` 为 NULL 的展示",
        validator=_validate_color,
    ),
)


@dataclass(frozen=True, slots=True)
class CollectionSettings:
    default_calendar_slug: str
    default_calendar_name: str
    default_contacts_slug: str
    default_contacts_name: str
    default_highlights_slug: str
    default_highlights_name: str
    default_calendar_color: str

    @classmethod
    def from_values(cls, values: SettingValues) -> CollectionSettings:
        return cls(
            default_calendar_slug=values.text("collections.default_calendar_slug"),
            default_calendar_name=values.text("collections.default_calendar_name"),
            default_contacts_slug=values.text("collections.default_contacts_slug"),
            default_contacts_name=values.text("collections.default_contacts_name"),
            default_highlights_slug=values.text("collections.default_highlights_slug"),
            default_highlights_name=values.text("collections.default_highlights_name"),
            default_calendar_color=values.text("collections.default_calendar_color"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
