"""首次向导 REST pydantic 模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from meridian.domain.users.service import MIN_PASSWORD_LENGTH


class SetupDefaultsOut(BaseModel):
    tzid: str
    week_start: int
    base_url: str


class SetupStatusOut(BaseModel):
    needs_setup: bool
    defaults: SetupDefaultsOut


class SetupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
    display_name: str | None = Field(default=None, max_length=255)
    tzid: str | None = Field(default=None, max_length=64)
    week_start: int | None = Field(default=None, ge=1, le=7)
    base_url: str | None = Field(default=None, max_length=512)
