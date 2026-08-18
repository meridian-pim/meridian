"""highlights.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="highlights.past_window_years",
        type=SettingType.INT,
        default=1,
        minimum=0,
        maximum=50,
        on_change=OnChange.REGENERATE_HIGHLIGHTS,
        description="Highlights 生成过去多少年的逐年事件",
        notes="--apply 立即入队全量对账；否则下一轮每日对账自愈。",
    ),
    SettingDescriptor(
        key="highlights.future_window_years",
        type=SettingType.INT,
        default=5,
        minimum=0,
        maximum=50,
        on_change=OnChange.REGENERATE_HIGHLIGHTS,
        description="Highlights 生成未来多少年的逐年事件",
        notes="--apply 立即入队全量对账；否则下一轮每日对账自愈。",
    ),
)


@dataclass(frozen=True, slots=True)
class HighlightsSettings:
    past_window_years: int
    future_window_years: int

    @classmethod
    def from_values(cls, values: SettingValues) -> HighlightsSettings:
        return cls(
            past_window_years=values.integer("highlights.past_window_years"),
            future_window_years=values.integer("highlights.future_window_years"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
