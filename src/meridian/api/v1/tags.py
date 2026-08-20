"""标签列表、改色、重命名、删除。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import TagCountsOut, TagOut, TagPatchIn
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.tags.service import UNSET, TagService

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


@router.patch("/{name}", summary="改色 / 重命名", response_model=TagOut)
async def patch_tag(
    name: str,
    body: TagPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> TagOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    runtime: RuntimeSettings = request.state.runtime
    tag = await TagService().update(
        session,
        user.id,
        name,
        color=fields.get("color", UNSET),
        new_name=fields.get("name", UNSET),
        runtime=runtime,
        meta=rest_write_meta(request, user),
    )
    counts = await TagService().list_with_counts(session, user.id)
    matched = next((row for row in counts if row.name == tag.name), None)
    return _tag_out(
        name=tag.name,
        display_name=tag.display_name,
        color=tag.color,
        event_count=0 if matched is None else matched.event_count,
        task_count=0 if matched is None else matched.task_count,
        contact_count=0 if matched is None else matched.contact_count,
    )


@router.delete("/{name}", summary="删除标签", status_code=204)
async def delete_tag(
    name: str,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    await TagService().delete(
        session,
        user.id,
        name,
        runtime=runtime,
        meta=rest_write_meta(request, user),
    )
    response.status_code = 204
    return response
