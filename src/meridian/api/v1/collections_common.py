"""日历 / 通讯录集合的 REST 序列化。"""

from __future__ import annotations

from typing import Any

from meridian.api.schemas import CollectionOut


def collection_out(row: Any) -> CollectionOut:
    return CollectionOut(
        id=row.id,
        type=row.type,
        slug=row.slug,
        name=row.name,
        description=row.description,
        color=row.color,
        display_order=row.display_order,
        source_type=row.source_type,
        supported_components=list(row.supported_components),
        calendar_timezone=row.calendar_timezone,
        writable=row.is_writable,
        sync_seq=row.sync_seq,
    )
