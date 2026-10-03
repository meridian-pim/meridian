"""一次性 CalDAV 导入 REST pydantic 模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class DavImportDiscoverIn(BaseModel):
    base_url: str
    username: str | None = None
    password: str | None = None


class DavImportCalendarOut(BaseModel):
    href: str
    display_name: str | None = None
    components: list[str] = Field(default_factory=list)


class DavImportDiscoverOut(BaseModel):
    calendars: list[DavImportCalendarOut]


class DavImportIn(BaseModel):
    base_url: str
    username: str | None = None
    password: str | None = None
    remote_href: str
    on_conflict: str = Field(
        default="skip",
        description="UID 冲突策略：skip / overwrite / duplicate",
    )
    collection_id: int | None = None
    create_collection_name: str | None = None

    @model_validator(mode="after")
    def _require_target(self) -> DavImportIn:
        name = (self.create_collection_name or "").strip()
        if name:
            return self
        if self.collection_id is None:
            raise ValueError("需要 collection_id 或 create_collection_name")
        return self


class DavImportResultOut(BaseModel):
    """导入计数与是否因运行时上限截断。"""

    collection_id: int
    created: int
    skipped: int
    overwritten: int
    duplicated: int
    failed: int
    errors: list[str]
    truncated: bool
