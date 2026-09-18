"""写入管线的 DTO。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WriteMeta:
    actor_type: str = "user"
    actor_id: int | None = None
    source: str = "rest"
    client_info: str | None = None
    if_match: str | None = None
    if_none_match: str | None = None
    compat_merge: bool = False
    overlay_writes: bool = True


@dataclass(frozen=True)
class PutResult:
    resource_id: int
    href: str
    etag: str
    sync_seq: int | None
    created: bool
    idempotent: bool
    uid: str | None
    component_type: str
