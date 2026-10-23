"""资源评论 REST 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from meridian.domain.resources.comments import MAX_COMMENT_LENGTH

CommentTargetType = Literal["event", "task", "contact"]


class CommentCreateIn(BaseModel):
    """新增评论请求。"""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=MAX_COMMENT_LENGTH)


class CommentPatchIn(BaseModel):
    """更新评论请求。"""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=MAX_COMMENT_LENGTH)


class CommentOut(BaseModel):
    """资源评论响应。"""

    id: int
    body: str
    created_at: datetime
    updated_at: datetime
