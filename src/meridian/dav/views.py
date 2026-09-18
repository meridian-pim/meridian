"""ORM → PropContext DTO. Duck-typed so this L1 module does not import meridian.db."""

from __future__ import annotations

from typing import Any

from meridian.dav.webdav.props import CollectionView, PrincipalView, ResourceView


def principal_view(user: Any) -> PrincipalView:
    return PrincipalView(
        username=user.username,
        display_name=user.display_name,
        email=user.email,
    )


def collection_view(
    collection: Any,
    href: str,
    *,
    overlay_rev: int = 0,
    show_original: bool = False,
) -> CollectionView:
    return CollectionView(
        id=collection.id,
        slug=collection.slug,
        name=collection.name,
        description=collection.description,
        color=collection.color,
        display_order=collection.display_order,
        source_type=collection.source_type,
        supported_components=list(collection.supported_components),
        sync_seq=collection.sync_seq,
        collection_type=collection.type,
        href=href,
        calendar_timezone=collection.calendar_timezone,
        overlay_rev=overlay_rev,
        show_original=show_original,
    )


def resource_view(
    resource: Any,
    *,
    include_data: bool = False,
    calendar_data: str | None = None,
    address_data: str | None = None,
) -> ResourceView:
    return ResourceView(
        href=resource.href,
        etag=resource.etag,
        content_type=resource.content_type,
        size_bytes=resource.size_bytes,
        component_type=resource.component_type,
        updated_at=resource.updated_at,
        raw_data=resource.raw_data if include_data else None,
        calendar_data=calendar_data,
        address_data=address_data,
    )
