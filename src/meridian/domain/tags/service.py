"""CATEGORIES ⇄ tags 同步，以及标签改名 / 改色 / 删除。

事务边界：由调用方持有 session，本服务只 flush，不 commit。
副作用：update / delete 经 ResourceService.put 重写相关资源的 CATEGORIES，
因此会追加 resource_versions 与 collection_changes。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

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
        for ref in refs:
            key = (user_id, ref.name)
            tag = self._by_name.get(key)
            if tag is None:
                tag = await self._repo.get_by_name(session, user_id, ref.name)
                if tag is None:
                    tag = await self._repo.add(
                        session,
                        Tag(user_id=user_id, name=ref.name, display_name=ref.display_name),
                    )
                self._by_name[key] = tag
            tag_ids.append(tag.id)
        await self._repo.replace_resource_tags(session, resource_id, tag_ids, clear=clear)

    async def list_for_resource(self, session: AsyncSession, resource_id: int) -> list[Tag]:
        """资源上的标签，按 name 排序。无副作用。"""
        return await self._repo.list_for_resource(session, resource_id)

    async def list_for_resources(
        self, session: AsyncSession, resource_ids: Sequence[int]
    ) -> dict[int, list[Tag]]:
        """批量读取资源标签，按 name 排序。无副作用。"""
        return await self._repo.list_for_resources(session, resource_ids)

    async def list_with_counts(self, session: AsyncSession, user_id: int) -> list[TagCount]:
        """当前用户的标签及按组件类型的存活资源计数。只查询。"""
        rows = await self._repo.list_with_counts(session, user_id)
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

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        name: str,
        *,
        color: str | _Unset | None = UNSET,
        new_name: str | _Unset = UNSET,
        runtime: RuntimeSettings,
        meta: WriteMeta,
    ) -> Tag:
        """改色和/或重命名。重命名会经写入管线改写所有存活资源的 CATEGORIES。

        事务边界：调用方持有 session；只 flush，不 commit。
        若目标名已存在则合并：资源改挂到已有标签，删除旧行。
        """
        tag = await self._require(session, user_id, name)
        if isinstance(color, _Unset):
            apply_color = False
            color_value: str | None = None
        else:
            apply_color = True
            color_value = _normalize_color(color)

        if not isinstance(new_name, _Unset):
            display = new_name.strip()
            normalized = normalize_tag_name(display)
            if not normalized:
                raise InvalidPayloadError("标签名不能为空")
            if normalized != tag.name:
                other = await self._repo.get_by_name(session, user_id, normalized)
                if other is not None and other.id != tag.id:
                    await self._rewrite_tag(
                        session,
                        tag_id=tag.id,
                        old_name=tag.name,
                        new_display=display,
                        runtime=runtime,
                        meta=meta,
                    )
                    if apply_color:
                        other.color = color_value
                    self._forget(user_id, tag.name)
                    await self._repo.delete(session, tag)
                    self._by_name[(user_id, other.name)] = other
                    return other
                old_name = tag.name
                self._forget(user_id, old_name)
                tag.name = normalized
                tag.display_name = display
                if apply_color:
                    tag.color = color_value
                await session.flush()
                self._by_name[(user_id, tag.name)] = tag
                await self._rewrite_tag(
                    session,
                    tag_id=tag.id,
                    old_name=old_name,
                    new_display=display,
                    runtime=runtime,
                    meta=meta,
                )
                return tag
            if display != tag.display_name:
                tag.display_name = display
                if apply_color:
                    tag.color = color_value
                await session.flush()
                await self._rewrite_tag(
                    session,
                    tag_id=tag.id,
                    old_name=tag.name,
                    new_display=display,
                    runtime=runtime,
                    meta=meta,
                )
                return tag

        if apply_color:
            tag.color = color_value
            await session.flush()
        return tag

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        name: str,
        runtime: RuntimeSettings,
        meta: WriteMeta,
    ) -> None:
        """从所有存活资源的 CATEGORIES 去掉该标签，然后删除 tags 行。

        事务边界：调用方持有 session；只 flush，不 commit。
        resource_tags 随 tags 行 CASCADE 删除。
        """
        tag = await self._require(session, user_id, name)
        await self._rewrite_tag(
            session,
            tag_id=tag.id,
            old_name=tag.name,
            new_display=None,
            runtime=runtime,
            meta=meta,
        )
        self._forget(user_id, tag.name)
        await self._repo.delete(session, tag)

    async def _require(self, session: AsyncSession, user_id: int, name: str) -> Tag:
        normalized = normalize_tag_name(name)
        if not normalized:
            raise NotFoundError("标签不存在", name=name)
        tag = await self._repo.get_by_name(session, user_id, normalized)
        if tag is None:
            raise NotFoundError("标签不存在", name=normalized)
        return tag

    def _forget(self, user_id: int, name: str) -> None:
        self._by_name.pop((user_id, name), None)

    async def _rewrite_tag(
        self,
        session: AsyncSession,
        *,
        tag_id: int,
        old_name: str,
        new_display: str | None,
        runtime: RuntimeSettings,
        meta: WriteMeta,
    ) -> None:
        from meridian.domain.resources.service import ResourceService

        resources = await self._repo.list_live_resources(session, tag_id)
        if not resources:
            return
        writer = ResourceService(runtime)
        write_meta = replace(meta, if_match=None, if_none_match=None, compat_merge=False)
        for resource in resources:
            raw = _replace_tag_in_raw(resource, old_name, new_display)
            await writer.put(
                session,
                collection_id=resource.collection_id,
                href=resource.href,
                raw_data=raw,
                meta=write_meta,
            )


def _normalize_color(value: str | None) -> str | None:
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
