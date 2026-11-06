"""外部源 View。不含 password / encrypted_credentials。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from meridian.db.models.external import ExternalCollection, ExternalSource


@dataclass(frozen=True, slots=True)
class ExternalSourceView:
    id: int
    user_id: int
    name: str
    kind: str
    base_url: str
    username: str | None
    sync_interval_seconds: int
    enabled: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    # consecutive_failures >= max_failures（通常伴随 enabled=False）
    stopped: bool


@dataclass(frozen=True, slots=True)
class IcsSubscriptionView:
    """供用户管理 ICS 订阅的安全摘要，不含加密或完整 URL。"""

    id: int
    name: str
    url: str
    collection_id: int
    sync_interval_seconds: int
    enabled: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    stopped: bool


@dataclass(frozen=True, slots=True)
class ExternalCollectionView:
    id: int
    source_id: int
    remote_href: str
    remote_display_name: str | None
    remote_sync_token: str | None
    remote_ctag: str | None
    local_collection_id: int | None
    enabled: bool
    last_sync_at: datetime | None
    last_error: str | None


@dataclass(frozen=True, slots=True)
class RemoteCollectionHint:
    """Discovery 输出，交给 reconcile。此处不做 HTTP。"""

    href: str
    display_name: str | None
    ctag: str | None
    sync_token: str | None
    supports_sync_collection: bool
    components: tuple[str, ...]


def to_view(row: ExternalSource, *, max_failures: int) -> ExternalSourceView:
    """ORM → View。绝不拷贝 encrypted_credentials。"""
    return ExternalSourceView(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        kind=str(row.kind),
        base_url=row.base_url,
        username=row.username,
        sync_interval_seconds=row.sync_interval_seconds,
        enabled=row.enabled,
        last_sync_at=row.last_sync_at,
        last_success_at=row.last_success_at,
        last_error=row.last_error,
        consecutive_failures=row.consecutive_failures,
        stopped=row.consecutive_failures >= max_failures,
    )


def to_collection_view(row: ExternalCollection) -> ExternalCollectionView:
    """ORM → View。无凭证字段。"""
    return ExternalCollectionView(
        id=row.id,
        source_id=row.source_id,
        remote_href=row.remote_href,
        remote_display_name=row.remote_display_name,
        remote_sync_token=row.remote_sync_token,
        remote_ctag=row.remote_ctag,
        local_collection_id=row.local_collection_id,
        enabled=row.enabled,
        last_sync_at=row.last_sync_at,
        last_error=row.last_error,
    )
