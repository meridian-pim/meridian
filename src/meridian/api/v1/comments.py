"""资源评论 REST API。评论保存在 sidecar，不改写 DAV 资源。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.comments import (
    CommentCreateIn,
    CommentOut,
    CommentPatchIn,
    CommentTargetType,
)
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.resource_comment import ResourceComment
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.comments import ResourceCommentService

router = APIRouter(prefix="/comments", tags=["comments"])


def _service(request: Request) -> ResourceCommentService:
    """用当前请求的运行时配置创建评论服务。"""
    runtime: RuntimeSettings = request.state.runtime
    return ResourceCommentService(runtime)


def _out(row: ResourceComment) -> CommentOut:
    """序列化评论响应。"""
    return CommentOut(
        id=row.id,
        body=row.body,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/{target_type}/{target_ref}", summary="列出目标评论", response_model=list[CommentOut])
async def list_comments(
    target_type: CommentTargetType,
    target_ref: str,
    session: ApiSession,
    user: ApiUser,
    request: Request,
) -> list[CommentOut]:
    """按时间列出当前用户指定目标的评论。"""
    rows = await _service(request).list_for_target(session, user.id, target_type, target_ref)
    return [_out(row) for row in rows]


@router.post(
    "/{target_type}/{target_ref}",
    status_code=201,
    summary="新增目标评论",
    response_model=CommentOut,
)
async def create_comment(
    target_type: CommentTargetType,
    target_ref: str,
    body: CommentCreateIn,
    session: ApiSession,
    user: ApiUser,
    request: Request,
) -> CommentOut:
    """为当前用户指定目标新增一条评论。"""
    row = await _service(request).create(session, user.id, target_type, target_ref, body.body)
    return _out(row)


@router.patch(
    "/{target_type}/{target_ref}/{comment_id}",
    summary="更新目标评论",
    response_model=CommentOut,
)
async def patch_comment(
    target_type: CommentTargetType,
    target_ref: str,
    comment_id: int,
    body: CommentPatchIn,
    session: ApiSession,
    user: ApiUser,
    request: Request,
) -> CommentOut:
    """更新当前用户目标下的一条评论。"""
    if comment_id <= 0:
        raise InvalidPayloadError("非法评论 ID", comment_id=comment_id)
    row = await _service(request).update(
        session, user.id, target_type, target_ref, comment_id, body.body
    )
    return _out(row)


@router.delete(
    "/{target_type}/{target_ref}/{comment_id}",
    status_code=204,
    summary="删除目标评论",
)
async def delete_comment(
    target_type: CommentTargetType,
    target_ref: str,
    comment_id: int,
    session: ApiSession,
    user: ApiUser,
    request: Request,
) -> None:
    """删除当前用户目标下的一条评论。"""
    if comment_id <= 0:
        raise InvalidPayloadError("非法评论 ID", comment_id=comment_id)
    await _service(request).delete(session, user.id, target_type, target_ref, comment_id)
