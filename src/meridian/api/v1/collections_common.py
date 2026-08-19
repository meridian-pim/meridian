"""日历 / 通讯录集合的 REST 序列化。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import func, select

from meridian.api.schemas.collections import CollectionKind, CollectionOut, CollectionSourceType
from meridian.core.urls import join_public_url
from meridian.dav.paths import COMPAT_ROOT, DAV_ROOT, collection_path
from meridian.db.models.resource import DavResource


async def live_resource_counts(session: Any, collection_ids: Sequence[int]) -> dict[int, int]:
    """一次聚合查询：各集合未删除资源数。空 id 列表不查库。"""
    if not collection_ids:
        return {}
    stmt = (
        select(DavResource.collection_id, func.count())
        .where(
            DavResource.collection_id.in_(list(collection_ids)),
            DavResource.deleted_at.is_(None),
        )
        .group_by(DavResource.collection_id)
    )
    rows = (await session.execute(stmt)).all()
    return {int(collection_id): int(count) for collection_id, count in rows}


def collection_out(
    row: Any,
    *,
    username: str,
    base_url: str,
    resource_count: int,
) -> CollectionOut:
    home = "calendars" if row.type == "calendar" else "addressbooks"
    dav = collection_path(username, row.slug, home=home, root=DAV_ROOT)
    compat = collection_path(username, row.slug, home=home, root=COMPAT_ROOT)
    return CollectionOut(
        id=row.id,
        type=cast(CollectionKind, row.type),
        slug=row.slug,
        name=row.name,
        description=row.description,
        color=row.color,
        display_order=row.display_order,
        source_type=cast(CollectionSourceType, row.source_type),
        supported_components=list(row.supported_components),
        calendar_timezone=row.calendar_timezone,
        writable=row.is_writable,
        sync_seq=row.sync_seq,
        dav_url=join_public_url(base_url, dav),
        compat_url=join_public_url(base_url, compat),
        resource_count=resource_count,
    )


async def serialize_collections(
    session: Any,
    rows: Sequence[Any],
    *,
    username: str,
    base_url: str,
) -> list[CollectionOut]:
    counts = await live_resource_counts(session, [row.id for row in rows])
    return [
        collection_out(
            row,
            username=username,
            base_url=base_url,
            resource_count=counts.get(row.id, 0),
        )
        for row in rows
    ]
