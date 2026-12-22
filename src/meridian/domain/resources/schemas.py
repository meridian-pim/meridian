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


@dataclass(frozen=True, slots=True)
class SnapshotResource:
    """资源归属校验视图。revision 是不可拆解的代次与内容标识。"""

    id: int
    uid: str | None
    revision: str
