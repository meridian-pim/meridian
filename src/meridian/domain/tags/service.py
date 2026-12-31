"""CATEGORIES ⇄ tags 同步，以及标签改色 / 分块改写。

事务边界：由调用方持有 session，本服务只 flush，不 commit。
改色只动 ``tags`` 行。重命名 / 合并 / 删除由任务 ``tags.rewrite`` 分块调用
``rewrite_chunk`` + ``finalize``，每块一次 commit。
副作用：``rewrite_chunk`` 经 ResourceService.put 重写 CATEGORIES，
因此会追加 resource_versions 与 collection_changes。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.resource import DavResource
from meridian.db.models.tag import Tag
from meridian.db.types import ComponentType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import normalize_tag_name, parse_categories
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.serialize import replace_categories
from meridian.formats.vcard.serialize import serialize as serialize_vcard
from meridian.formats.vcard.structure import escape as escape_vcard
from meridian.formats.vcard.structure import parse_card

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class _Unset:
    __slots__ = ()


UNSET = _Unset()


@dataclass(frozen=True, slots=True)
class TagCount:
    name: str
    display_name: str
    color: str | None
    event_count: int
    task_count: int
    contact_count: int


class TagService:
    def __init__(self) -> None:
        self._repo = TagRepository()
        self._by_name: dict[tuple[int, str], Tag] = {}

    async def sync_categories(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        resource_id: int,
        categories: list[str],
        clear: bool = True,
    ) -> None:
        refs = parse_categories(categories)
        tag_ids: list[int] = []
        next_sort_order: int | None = None
        for ref in refs:
            key = (user_id, ref.name)
            tag = self._by_name.get(key)
            if tag is None:
                # 与空标签改名互斥，防止查到旧名后挂到已改名的 ID。
                tag = await session.scalar(
                    select(Tag)
                    .where(Tag.user_id == user_id, Tag.name == ref.name)
                    .with_for_update(read=True, key_share=True)
                )
                if tag is None:
                    if next_sort_order is None:
                        next_sort_order = await self._repo.next_sort_order(session, user_id)
                    tag = await self._repo.add(
                        session,
                        Tag(
                            user_id=user_id,
                            name=ref.name,
                            display_name=ref.display_name,
                            sort_order=next_sort_order,
                        ),
                    )
                    next_sort_order += 1
                self._by_name[key] = tag
            tag_ids.append(tag.id)
        await self._repo.replace_resource_tags(session, resource_id, tag_ids, clear=clear)

    async def list_for_resource(
        self,
        session: AsyncSession,
        resource_id: int,
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> list[Tag]:
        """读取资源标签，默认按用户自定义显示顺序；可为 MCP 保留名称顺序。"""
        return await self._repo.list_for_resource(session, resource_id, order_by=order_by)

    async def list_for_resources(
        self,
        session: AsyncSession,
        resource_ids: Sequence[int],
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> dict[int, list[Tag]]:
        """批量读取资源标签，默认按用户自定义显示顺序。"""
        return await self._repo.list_for_resources(session, resource_ids, order_by=order_by)

    async def reorder(self, session: AsyncSession, user_id: int, names: list[str]) -> list[str]:
        """保存用户标签顺序；并发新建的标签会保留在提交顺序之后。"""
        normalized_names = [normalize_tag_name(name) for name in names]
        if any(not name for name in normalized_names):
            raise InvalidPayloadError("标签顺序中包含空名称")
        if len(normalized_names) != len(set(normalized_names)):
            raise InvalidPayloadError("标签顺序中包含重复名称")

        tags = await self._repo.list_for_user(session, user_id, for_update=True)
        by_name = {tag.name: tag for tag in tags}
        if any(name not in by_name for name in normalized_names):
            raise InvalidPayloadError("标签顺序包含不存在或不属于当前用户的标签")

        requested = set(normalized_names)
        ordered = [by_name[name] for name in normalized_names]
        ordered.extend(tag for tag in tags if tag.name not in requested)
        for sort_order, tag in enumerate(ordered):
            tag.sort_order = sort_order
        await session.flush()
        return [tag.name for tag in ordered]

    async def list_with_counts(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> list[TagCount]:
        """读取当前用户标签及存活资源计数，默认按显示顺序排列。"""
        rows = await self._repo.list_with_counts(session, user_id, order_by=order_by)
        return [
            TagCount(
                name=tag.name,
                display_name=tag.display_name,
                color=tag.color,
                event_count=events,
                task_count=tasks,
                contact_count=contacts,
            )
            for tag, events, tasks, contacts in rows
        ]

    async def get(self, session: AsyncSession, user_id: int, name: str) -> Tag | None:
        normalized = normalize_tag_name(name)
        if not normalized:
            return None
        return await self._repo.get_by_name(session, user_id, normalized)

    async def require(self, session: AsyncSession, user_id: int, name: str) -> Tag:
        normalized = normalize_tag_name(name)
        if not normalized:
            raise NotFoundError("标签不存在", name=name)
        tag = await self._repo.get_by_name(session, user_id, normalized)
        if tag is None:
            raise NotFoundError("标签不存在", name=normalized)
        return tag

    async def count_live(self, session: AsyncSession, user_id: int, name: str) -> int:
        tag = await self.get(session, user_id, name)
        if tag is None:
            return 0
        return await self._repo.count_live_resources(session, tag.id)

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        name: str,
        *,
        color: str | _Unset | None = UNSET,
    ) -> Tag:
        """只改 ``tags.color``。颜色不进 blob。调用方持有 session；只 flush。"""
        tag = await self.require(session, user_id, name)
        if isinstance(color, _Unset):
            return tag
        tag.color = normalize_color(color)
        await session.flush()
        return tag

    async def rewrite_chunk(
        self,
        session: AsyncSession,
        user_id: int,
        name: str,
        *,
        new_display: str | None,
        runtime: RuntimeSettings,
        meta: WriteMeta,
        limit: int,
    ) -> int:
        """重写当前仍挂着该标签的至多 ``limit`` 条存活资源。只 flush。

        每次调用重新查询，不使用事先拍下的资源列表。标签行已不在则返回 0。
        """
        from meridian.domain.resources.service import ResourceService

        tag = await self.get(session, user_id, name)
        if tag is None:
            return 0
        resources = await self._repo.list_live_resources(session, tag.id, limit=limit)
        if not resources:
            return 0
        writer = ResourceService(runtime)
        write_meta = replace(meta, if_match=None, if_none_match=None, compat_merge=False)
        for resource in resources:
            raw = _replace_tag_in_raw(resource, tag.name, new_display)
            await writer.put(
                session,
                collection_id=resource.collection_id,
                href=resource.href,
                raw_data=raw,
                meta=write_meta,
            )
        return len(resources)

    async def finalize(
        self,
        session: AsyncSession,
        user_id: int,
        name: str,
        *,
        new_name: str | None,
        color: str | None = None,
        apply_color: bool = False,
        target_existed: bool = False,
    ) -> Tag | None:
        """在不再有存活资源挂旧标签之后，改名 / 合并 / 删除 ``tags`` 行。只 flush。

        旧行已不在（重跑）则视为完成。仍有存活资源时不动行，留给下一轮 chunk。
        """
        tag = await self.get(session, user_id, name)
        if tag is None:
            if new_name is None:
                return None
            return await self.get(session, user_id, new_name)
        if await self._repo.count_live_resources(session, tag.id) > 0:
            return tag
        color_value = normalize_color(color) if apply_color else None
        if new_name is None:
            self._forget(user_id, tag.name)
            await self._repo.delete(session, tag)
            return None
        display = new_name.strip()
        normalized = normalize_tag_name(display)
        if not normalized:
            raise InvalidPayloadError("标签名不能为空")
        if normalized == tag.name:
            tag.display_name = display
            if apply_color:
                tag.color = color_value
            await session.flush()
            return tag
        other = await self._repo.get_by_name(session, user_id, normalized)
        if other is not None and other.id != tag.id:
            if apply_color:
                other.color = color_value
            elif not target_existed and other.color is None:
                other.color = tag.color
            self._forget(user_id, tag.name)
            await self._repo.delete(session, tag)
            self._by_name[(user_id, other.name)] = other
            return other
        self._forget(user_id, tag.name)
        tag.name = normalized
        tag.display_name = display
        if apply_color:
            tag.color = color_value
        await session.flush()
        self._by_name[(user_id, tag.name)] = tag
        return tag

    def _forget(self, user_id: int, name: str) -> None:
        self._by_name.pop((user_id, name), None)


def normalize_color(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    if _COLOR_RE.fullmatch(stripped) is None:
        raise InvalidPayloadError("颜色必须是 #RRGGBB", color=value)
    return stripped


def _replace_tag_in_raw(resource: DavResource, old_name: str, new_display: str | None) -> bytes:
    categories = _categories_of(resource)
    updated = _swap_category(categories, old_name, new_display)
    if resource.component_type == ComponentType.VCARD:
        return _replace_vcard_categories(resource.raw_data, updated)
    return replace_categories(resource.raw_data, updated)


def _categories_of(resource: DavResource) -> list[str]:
    if resource.component_type == ComponentType.VCARD:
        prop = parse_card(resource.raw_data).get("CATEGORIES")
        if prop is None:
            return []
        return [part.strip() for part in prop.value.split(",") if part.strip()]
    return list(parse_ical(resource.raw_data).categories)


def _replace_vcard_categories(raw: str | bytes, categories: list[str]) -> bytes:
    card = parse_card(raw)
    if categories:
        card.replace("CATEGORIES", ",".join(escape_vcard(item) for item in categories))
    else:
        card.remove_all("CATEGORIES")
    return serialize_vcard(card)


def _swap_category(categories: list[str], old_name: str, new_display: str | None) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    replaced = False
    for item in categories:
        if normalize_tag_name(item) == old_name:
            if new_display is None:
                continue
            key = normalize_tag_name(new_display)
            if key not in seen:
                result.append(new_display)
                seen.add(key)
            replaced = True
            continue
        key = normalize_tag_name(item)
        if not key or key in seen:
            continue
        result.append(item)
        seen.add(key)
    if new_display is not None and not replaced:
        key = normalize_tag_name(new_display)
        if key and key not in seen:
            result.append(new_display)
    return result
