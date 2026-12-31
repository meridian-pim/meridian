"""标签列表、改色、重命名、删除。"""

from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import select

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import TagCountsOut, TagOperationOut, TagOrderIn, TagOut, TagPatchIn
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.user import User
from meridian.domain.jobs.service import JobService
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import UNSET, TagService, normalize_color
from meridian.jobs.tasks.tags import JOB_NAME

router = APIRouter(prefix="/tags", tags=["tags"])


def _tag_out(
    *,
    name: str,
    display_name: str,
    color: str | None,
    event_count: int,
    task_count: int,
    contact_count: int,
) -> TagOut:
    return TagOut(
        name=name,
        display_name=display_name,
        color=color,
        counts=TagCountsOut(event=event_count, task=task_count, contact=contact_count),
    )


async def _tag_out_for(session: ApiSession, user_id: int, tag_name: str) -> TagOut:
    counts = await TagService().list_with_counts(session, user_id)
    matched = next((row for row in counts if row.name == tag_name), None)
    if matched is None:
        tag = await TagService().require(session, user_id, tag_name)
        return _tag_out(
            name=tag.name,
            display_name=tag.display_name,
            color=tag.color,
            event_count=0,
            task_count=0,
            contact_count=0,
        )
    return _tag_out(
        name=matched.name,
        display_name=matched.display_name,
        color=matched.color,
        event_count=matched.event_count,
        task_count=matched.task_count,
        contact_count=matched.contact_count,
    )


def _operation_out(
    *,
    queue_id: int,
    state: str,
    processed: int = 0,
    total: int = 0,
    error: str | None = None,
) -> TagOperationOut:
    return TagOperationOut(id=queue_id, state=state, processed=processed, total=total, error=error)


def _progress_counts(progress: dict[str, object]) -> tuple[int, int]:
    raw_done = progress.get("done", 0)
    raw_total = progress.get("total", 0)
    done = raw_done if isinstance(raw_done, int) and not isinstance(raw_done, bool) else 0
    total = raw_total if isinstance(raw_total, int) and not isinstance(raw_total, bool) else 0
    return done, total


def _owned_user_id(payload: dict[str, object]) -> int | None:
    raw = payload.get("user_id")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


async def _enqueue_rewrite(
    session: ApiSession,
    user: ApiUser,
    *,
    name: str,
    new_name: str | None,
    apply_color: bool,
    color: str | None,
) -> TagOperationOut:
    # 与设备目录写入按同一账号串行，防止校验后还未入队时空标签被改名。
    await session.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    tags = TagService()
    tag = await tags.require(session, user.id, name)
    target_existed = False
    if new_name is not None:
        other = await tags.get(session, user.id, normalize_tag_name(new_name))
        target_existed = other is not None and other.id != tag.id
    payload: dict[str, object] = {
        "user_id": user.id,
        "name": tag.name,
        "new_name": new_name,
        "apply_color": apply_color,
        "target_existed": target_existed,
    }
    if apply_color:
        payload["color"] = color
    item = await JobService().enqueue(
        session,
        JOB_NAME,
        payload=payload,
        trigger="manual",
        dedupe_key=f"{JOB_NAME}:{user.id}:{tag.name}",
        actor_id=user.id,
        enqueued_by=f"user:{user.id}",
    )
    return _operation_out(queue_id=item.id, state=item.state)


@router.get("", summary="列出标签及使用计数", response_model=PageOut[TagOut])
async def list_tags(session: ApiSession, user: ApiUser) -> PageOut[TagOut]:
    rows = await TagService().list_with_counts(session, user.id)
    return PageOut(
        items=[
            _tag_out(
                name=row.name,
                display_name=row.display_name,
                color=row.color,
                event_count=row.event_count,
                task_count=row.task_count,
                contact_count=row.contact_count,
            )
            for row in rows
        ],
        next_cursor=None,
    )


@router.put("/order", summary="调整标签显示顺序", status_code=204)
async def reorder_tags(body: TagOrderIn, session: ApiSession, user: ApiUser) -> Response:
    """保存当前用户的标签顺序；新建标签会继续排在目录末尾。"""
    await TagService().reorder(session, user.id, body.names)
    return Response(status_code=204)


@router.get(
    "/operations/{operation_id}",
    summary="标签改写任务进度",
    response_model=TagOperationOut,
)
async def get_tag_operation(
    operation_id: int, session: ApiSession, user: ApiUser
) -> TagOperationOut:
    jobs = JobService()
    try:
        item = await jobs.get_queue_item(session, operation_id)
    except NotFoundError:
        raise NotFoundError("标签操作不存在", id=operation_id) from None
    if item.job_name != JOB_NAME or _owned_user_id(dict(item.payload)) != user.id:
        raise NotFoundError("标签操作不存在", id=operation_id)
    runs = await jobs.list_runs(session, queue_id=item.id, limit=1)
    processed, total = (0, 0)
    error = item.last_error
    if runs:
        processed, total = _progress_counts(dict(runs[0].progress))
        if runs[0].error:
            error = runs[0].error
    return _operation_out(
        queue_id=item.id,
        state=item.state,
        processed=processed,
        total=total,
        error=error,
    )


@router.patch(
    "/{name}",
    summary="改色 / 重命名",
    response_model=None,
    responses={
        200: {"model": TagOut, "description": "改色完成"},
        202: {"model": TagOperationOut, "description": "重命名 / 合并已入队"},
    },
)
async def patch_tag(
    name: str,
    body: TagPatchIn,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> TagOut | TagOperationOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    has_name = "name" in fields
    has_color = "color" in fields
    color_value: str | None = None
    if has_color:
        color_value = normalize_color(fields["color"])
    if has_name:
        display = str(fields["name"]).strip()
        normalized = normalize_tag_name(display)
        if not normalized:
            raise InvalidPayloadError("标签名不能为空")
        tag = await TagService().require(session, user.id, name)
        if normalized != tag.name or display != tag.display_name:
            accepted = await _enqueue_rewrite(
                session,
                user,
                name=tag.name,
                new_name=display,
                apply_color=has_color,
                color=color_value,
            )
            response.status_code = 202
            response.headers["Location"] = f"/api/v1/tags/operations/{accepted.id}"
            return accepted
        if not has_color:
            return await _tag_out_for(session, user.id, tag.name)
    tag = await TagService().update(
        session,
        user.id,
        name,
        color=color_value if has_color else UNSET,
    )
    return await _tag_out_for(session, user.id, tag.name)


@router.delete(
    "/{name}",
    summary="删除标签",
    status_code=202,
    response_model=TagOperationOut,
)
async def delete_tag(
    name: str,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> TagOperationOut:
    tag = await TagService().require(session, user.id, name)
    accepted = await _enqueue_rewrite(
        session,
        user,
        name=tag.name,
        new_name=None,
        apply_color=False,
        color=None,
    )
    response.headers["Location"] = f"/api/v1/tags/operations/{accepted.id}"
    return accepted
