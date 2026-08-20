"""外部日历源 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ExternalSourceCreateIn(BaseModel):
    name: str
    base_url: str
    username: str | None = None
    password: str | None = None
    sync_interval_seconds: int | None = None


class ExternalSourcePatchIn(BaseModel):
    name: str | None = None
    base_url: str | None = None
    username: str | None = None
    password: str | None = None  # omit = keep; empty string = clear
    enabled: bool | None = None
    sync_interval_seconds: int | None = None


class ExternalSourceOut(BaseModel):
    id: int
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
    stopped: bool


class ExternalCollectionOut(BaseModel):
    id: int
    remote_href: str
    remote_display_name: str | None
    local_collection_id: int | None
    enabled: bool
    last_sync_at: datetime | None
    last_error: str | None


class ExternalCollectionPatchIn(BaseModel):
    enabled: bool


class ConnectionTestIn(BaseModel):
    base_url: str
    username: str | None = None
    password: str | None = None


class DiscoveredCalendarOut(BaseModel):
    href: str
    display_name: str | None = None
    supports_sync_collection: bool


class ConnectionTestOut(BaseModel):
    ok: bool
    calendars: list[DiscoveredCalendarOut]
    error: str | None = None


class SyncEnqueueOut(BaseModel):
    queue_id: int
    job_name: str
    state: str
