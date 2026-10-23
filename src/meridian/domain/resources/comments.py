"""资源评论 sidecar 的仓储与领域服务。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.resource_comment import ResourceComment
from meridian.db.types import CollectionType, ComponentType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.overlay.resolve import resolve_calendar_target
from meridian.domain.resources.service import ResourceService, queue_live_notify

CommentTargetType = Literal["event", "task", "contact"]

_COMPONENTS: dict[CommentTargetType, ComponentType] = {
    "event": ComponentType.VEVENT,
    "task": ComponentType.VTODO,
    "contact": ComponentType.VCARD,
}
# 评论正文上限由领域服务统一执行，REST schema 复用此值，MCP 也经过相同校验。
MAX_COMMENT_LENGTH = 100_000


@dataclass(frozen=True, slots=True)
class ResolvedCommentTarget:
    """经用户权限与组件类型校验后的评论目标。"""

    resource_id: int | None
    overlay_id: int | None
    component_type: ComponentType


class ResourceCommentRepository:
    """执行资源评论的 SQL 查询与写入。"""

    async def list_for_target(
        self,
        session: AsyncSession,
        *,
        resource_id: int | None,
        overlay_id: int | None,
    ) -> list[ResourceComment]:
        """按创建时间稳定排序，列出指定目标的评论。"""
        stmt = select(ResourceComment)
        if resource_id is not None:
            stmt = stmt.where(ResourceComment.resource_id == resource_id)
        else:
            stmt = stmt.where(ResourceComment.overlay_id == overlay_id)
        stmt = stmt.order_by(ResourceComment.created_at.asc(), ResourceComment.id.asc())
        return list((await session.scalars(stmt)).all())

    async def get_for_target(
        self,
        session: AsyncSession,
        comment_id: int,
        *,
        resource_id: int | None,
        overlay_id: int | None,
    ) -> ResourceComment | None:
        """按评论 ID 和所属目标读取评论。"""
        stmt = select(ResourceComment).where(ResourceComment.id == comment_id)
        if resource_id is not None:
            stmt = stmt.where(ResourceComment.resource_id == resource_id)
        else:
            stmt = stmt.where(ResourceComment.overlay_id == overlay_id)
        return cast(ResourceComment | None, await session.scalar(stmt))

    async def add(self, session: AsyncSession, row: ResourceComment) -> ResourceComment:
        """写入评论并 flush。"""
        session.add(row)
        await session.flush()
        return row

    async def delete(self, session: AsyncSession, row: ResourceComment) -> None:
        """删除评论并 flush。"""
        await session.delete(row)
        await session.flush()


class ResourceCommentService:
    """校验评论目标，并管理评论 sidecar 生命周期。"""

    def __init__(self, runtime: RuntimeSettings) -> None:
        self._repo = ResourceCommentRepository()
        self._resources = ResourceService(runtime)
        self._collections = CollectionService()

    async def list_for_target(
        self,
        session: AsyncSession,
        user_id: int,
        target_type: CommentTargetType,
        target_ref: str,
    ) -> list[ResourceComment]:
        """列出当前用户目标下的评论。"""
        target = await self.resolve_target(session, user_id, target_type, target_ref)
        return await self._repo.list_for_target(
            session, resource_id=target.resource_id, overlay_id=target.overlay_id
        )

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        target_type: CommentTargetType,
        target_ref: str,
        body: str,
    ) -> ResourceComment:
        """创建评论。事务由调用方持有，本方法只 flush。"""
        normalized = _validate_body(body)
        target = await self.resolve_target(session, user_id, target_type, target_ref)
        row = await self._repo.add(
            session,
            ResourceComment(
                resource_id=target.resource_id,
                overlay_id=target.overlay_id,
                body=normalized,
            ),
        )
        _notify(session, user_id, target.component_type)
        return row

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        target_type: CommentTargetType,
        target_ref: str,
        comment_id: int,
        body: str,
    ) -> ResourceComment:
        """更新评论正文，不修改创建时间。事务由调用方持有。"""
        normalized = _validate_body(body)
        target = await self.resolve_target(session, user_id, target_type, target_ref)
        row = await self._repo.get_for_target(
            session,
            comment_id,
            resource_id=target.resource_id,
            overlay_id=target.overlay_id,
        )
        if row is None:
            raise NotFoundError("评论不存在", comment_id=comment_id)
        row.body = normalized
        await session.flush()
        await session.refresh(row, attribute_names=["updated_at"])
        _notify(session, user_id, target.component_type)
        return row

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        target_type: CommentTargetType,
        target_ref: str,
        comment_id: int,
    ) -> None:
        """删除目标下的一条评论。事务由调用方持有。"""
        target = await self.resolve_target(session, user_id, target_type, target_ref)
        row = await self._repo.get_for_target(
            session,
            comment_id,
            resource_id=target.resource_id,
            overlay_id=target.overlay_id,
        )
        if row is None:
            raise NotFoundError("评论不存在", comment_id=comment_id)
        await self._repo.delete(session, row)
        _notify(session, user_id, target.component_type)

    async def resolve_target(
        self,
        session: AsyncSession,
        user_id: int,
        target_type: CommentTargetType,
        target_ref: str,
    ) -> ResolvedCommentTarget:
        """解析并校验当前用户可评论的资源或 overlay-add。"""
        component_type = _COMPONENTS[target_type]
        if target_type in {"event", "task"}:
            calendar_target = await resolve_calendar_target(
                session,
                user_id,
                target_ref,
                component_type,
                resources=self._resources,
                collections=self._collections,
            )
            if calendar_target.resource is not None:
                return ResolvedCommentTarget(
                    resource_id=calendar_target.resource.id,
                    overlay_id=None,
                    component_type=component_type,
                )
            if calendar_target.overlay_id is None:
                raise NotFoundError("资源不存在", resource_ref=target_ref)
            return ResolvedCommentTarget(
                resource_id=None,
                overlay_id=calendar_target.overlay_id,
                component_type=component_type,
            )

        resource = await _get_contact_resource(
            session, self._resources, self._collections, user_id, target_ref
        )
        return ResolvedCommentTarget(
            resource_id=resource.id,
            overlay_id=None,
            component_type=component_type,
        )


async def _get_contact_resource(
    session: AsyncSession,
    resources: ResourceService,
    collections: CollectionService,
    user_id: int,
    target_ref: str,
) -> DavResource:
    """按数字 ID 或 UID 解析并校验联系人目标。"""
    if target_ref.startswith("uid:"):
        resource = await resources.get_owned_by_uid(session, user_id, target_ref[4:])
    else:
        try:
            resource_id = int(target_ref)
        except ValueError as exc:
            raise InvalidPayloadError("非法联系人资源 ID", resource_ref=target_ref) from exc
        if resource_id <= 0:
            raise InvalidPayloadError("非法联系人资源 ID", resource_ref=target_ref)
        resource = await resources.get_owned(session, user_id, resource_id)
    collection: DavCollection = await collections.get_owned(
        session, user_id, resource.collection_id
    )
    if (
        resource.component_type != ComponentType.VCARD
        or collection.type != CollectionType.ADDRESSBOOK
    ):
        raise NotFoundError("联系人不存在", resource_ref=target_ref)
    return resource


def _validate_body(body: str) -> str:
    """拒绝空白或超长正文并保留其余 Markdown 源码。"""
    if not body.strip():
        raise InvalidPayloadError("评论正文不能为空")
    if len(body) > MAX_COMMENT_LENGTH:
        raise InvalidPayloadError("评论正文不能超过 100000 个字符")
    return body


def _notify(session: AsyncSession, user_id: int, component_type: ComponentType) -> None:
    """评论变化后通知对应资源详情订阅者。"""
    kind = {
        ComponentType.VEVENT: "events",
        ComponentType.VTODO: "tasks",
        ComponentType.VCARD: "contacts",
    }[component_type]
    queue_live_notify(session, user_id, kind)
