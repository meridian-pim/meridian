"""occurrence.* 运行时配置。"""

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
        key="occurrence.past_window_days",
        type=SettingType.INT,
        default=365,
        minimum=0,
        maximum=36500,
        on_change=OnChange.REINDEX_OCCURRENCES,
        description="展开过去多少天的 occurrence",
        notes="改后需重建投影才会反映到已有资源",
    ),
    SettingDescriptor(
        key="occurrence.future_window_days",
        type=SettingType.INT,
        default=730,
        minimum=1,
        maximum=36500,
        on_change=OnChange.REINDEX_OCCURRENCES,
        description="展开未来多少天的 occurrence",
        notes="改后需重建投影才会反映到已有资源",
    ),
    SettingDescriptor(
        key="occurrence.max_per_resource",
        type=SettingType.INT,
        default=10000,
        minimum=1,
        maximum=1000000,
        on_change=OnChange.REINDEX_OCCURRENCES,
        description="单个资源最多展开多少条 occurrence",
        notes="改后需重建投影才会反映到已有资源",
    ),
)


@dataclass(frozen=True, slots=True)
class OccurrenceSettings:
    past_window_days: int
    future_window_days: int
    max_per_resource: int

    @classmethod
    def from_values(cls, values: SettingValues) -> OccurrenceSettings:
        return cls(
            past_window_days=values.integer("occurrence.past_window_days"),
            future_window_days=values.integer("occurrence.future_window_days"),
            max_per_resource=values.integer("occurrence.max_per_resource"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
