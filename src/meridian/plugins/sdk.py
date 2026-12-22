"""宿主给插件的日历 / 待办 / 联系人 / 工时门面。

每次请求或 job tick 用当前 session 调用；不要把服务实例挂在 ``PluginContext``
上长期持有。运行期不直接读写 ORM：数据读取与变更都走 domain service。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cmp_to_key
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.ids import is_valid_slug, new_rest_href, new_uid, slugify
from meridian.db.types import ComponentType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.schemas import ContactFields
from meridian.domain.contacts.write import ContactWriteService, prepare_contact_fields
from meridian.domain.events.schemas import EventFields, PartialEventFields
from meridian.domain.events.service import EventService
from meridian.domain.events.write import EventWriteService
from meridian.domain.reminders.service import ReminderService
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.task_sort_presets.compare import compare_tasks
from meridian.domain.task_sort_presets.schemas import TaskSortKey, validate_keys
from meridian.domain.task_sort_presets.service import TaskSortPresetService
from meridian.domain.tasks.schemas import PartialTaskFields, TaskFields
from meridian.domain.tasks.service import TaskService
from meridian.domain.tasks.write import TaskWriteService
from meridian.domain.time_records.service import TimeRecordService
from meridian.formats.ical.from_fields import from_event_fields, from_task_fields
from meridian.formats.ical.recurrence_edit import update_all
from meridian.formats.vcard.from_fields import from_fields
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.patch import patch

if TYPE_CHECKING:
    from meridian.core.settings_registry import SettingValue
    from meridian.db.models.collection import DavCollection
    from meridian.db.models.resource import DavResource

CollectionKind = Literal["calendar", "addressbook"]
PluginOverlayState = Literal["none", "patch", "hide", "add"]

_SYSTEM_JOB = WriteMeta(actor_type="system", source="job")
_SLUG_TRIES = 50


def user_write_meta(user_id: int, *, if_match: str | None = None) -> WriteMeta:
    return WriteMeta(actor_type="user", actor_id=user_id, source="rest", if_match=if_match)


def plugin_collection_slug(plugin_id: str, stem: str) -> str:
    """``plugin-<id>-<stem>``，下划线改成连字符，最长 64。"""
    id_part = plugin_id.replace("_", "-")
    stem_part = slugify(stem, fallback="item")
    prefix = f"plugin-{id_part}-"
    budget = 64 - len(prefix)
    if budget < 1:
        trimmed = f"plugin-{id_part}"[:64].rstrip("-")
        return trimmed if is_valid_slug(trimmed) else "plugin-item"
    slug = prefix + stem_part[:budget].rstrip("-")
    if is_valid_slug(slug):
        return slug
    fallback = slugify(slug, fallback="plugin-item")
    return fallback[:64].rstrip("-")


def _user_meta(user_id: int, *, if_match: str | None = None) -> WriteMeta:
    return user_write_meta(user_id, if_match=if_match)


@dataclass(frozen=True, slots=True)
class PluginOccurrenceView:
    """面向插件的日历实例 DTO；只含覆盖后字段，不暴露资源原文。"""

    id: int | str
    uid: str | None
    collection_id: int
    recurrence_id: str | None
    instance_start: str | None
    instance_end: str | None
    summary: str | None
    due: str | None
    is_all_day: bool
    undated: bool
    overlay: PluginOverlayState
    overlay_hidden: bool
    status: str | None
    priority: int | None
    percent_complete: int | None


def _plugin_occurrence_views(
    rows: list[Any],
) -> list[PluginOccurrenceView]:
    """把日历领域实例映射为插件稳定视图，不读取或返回 iCalendar 原文。"""
    result: list[PluginOccurrenceView] = []
    for row in rows:
        resource_id = getattr(row, "resource_id", None)
        ident: int | str = (
            int(resource_id) if resource_id is not None else f"uid:{getattr(row, 'uid', '')}"
        )
        is_all_day = bool(getattr(row, "is_all_day", False))
        start = getattr(row, "instance_start", None)
        end = getattr(row, "instance_end", None)
        undated = start is None
        instance_start = _plugin_time_text(start)
        instance_end = _plugin_time_text(end)
        due_value = getattr(row, "due_utc", None)
        due = _plugin_time_text(due_value)
        overlay_value = getattr(row, "overlay", "none")
        if overlay_value == "patch":
            overlay: PluginOverlayState = "patch"
        elif overlay_value == "hide":
            overlay = "hide"
        elif overlay_value == "add":
            overlay = "add"
        else:
            overlay = "none"
        result.append(
            PluginOccurrenceView(
                id=ident,
                uid=getattr(row, "uid", None),
                collection_id=int(row.collection_id),
                recurrence_id=getattr(row, "recurrence_id", None),
                instance_start=instance_start,
                instance_end=instance_end,
                summary=getattr(row, "summary", None),
                due=due,
                is_all_day=is_all_day,
                undated=undated,
                overlay=overlay,
                overlay_hidden=bool(getattr(row, "overlay_hidden", overlay == "hide")),
                status=getattr(row, "status", None),
                priority=getattr(row, "priority", None),
                percent_complete=getattr(row, "percent_complete", None),
            )
        )
    return result


def _plugin_time_text(value: datetime | None) -> str | None:
    """按 Widget API 同一规则输出原实例时间的 ISO 表示。"""
    return None if value is None else value.isoformat()


async def _owned_calendar_ids(
    collections: CollectionService,
    session: AsyncSession,
    user_id: int,
    collection_ids: list[int],
) -> list[int]:
    """确认 collection id 均属于当前用户的日历，再去重保序。"""
    ids = list(dict.fromkeys(collection_ids))
    for collection_id in ids:
        collection = await collections.get_owned(session, user_id, collection_id)
        if collection.type != "calendar":
            raise InvalidPayloadError("集合不是日历", collection_id=collection_id)
    return ids


class PluginCollections:
    """申请 / 读取集合。禁用插件不会自动删这些行。"""

    def __init__(self, plugin_id: str, runtime: RuntimeSettings) -> None:
        self._plugin_id = plugin_id
        self._runtime = runtime
        self._svc = CollectionService()

    def require_writable(self, collection: DavCollection) -> None:
        """generated / external 不能当本地可写集改。"""
        self._svc.assert_writable(collection)

    async def get(self, session: AsyncSession, user_id: int, collection_id: int) -> DavCollection:
        return await self._svc.get_owned(session, user_id, collection_id)

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        return await self._svc.list_for_user(session, user_id)

    async def list_owned(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        prefix = f"plugin-{self._plugin_id.replace('_', '-')}-"
        return [
            row for row in await self.list_for_user(session, user_id) if row.slug.startswith(prefix)
        ]

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        name: str,
        kind: CollectionKind,
        writable: bool,
        stem: str | None = None,
        description: str | None = None,
        color: str | None = None,
        display_order: int = 0,
    ) -> DavCollection:
        """``writable=True`` → local；否则 generated。只 flush，不 commit。"""
        collection_type = "calendar" if kind == "calendar" else "addressbook"
        source_type = "local" if writable else "generated"
        slug = await self._allocate_slug(session, user_id, collection_type, stem or name)
        return await self._svc.create_with_slug(
            session,
            user_id=user_id,
            collection_type=collection_type,
            slug=slug,
            name=name,
            description=description,
            color=color,
            display_order=display_order,
            source_type=source_type,
            runtime=self._runtime,
        )

    async def delete(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> DavCollection:
        """软删本插件拥有的集合。自有 generated 走 force；其它仍要求可写。"""
        collection = await self.get(session, user_id, collection_id)
        prefix = f"plugin-{self._plugin_id.replace('_', '-')}-"
        owned_generated = collection.source_type == "generated" and collection.slug.startswith(
            prefix
        )
        if owned_generated:
            return await self._svc.soft_delete(
                session, collection_id, runtime=self._runtime, force=True
            )
        self.require_writable(collection)
        return await self._svc.soft_delete(session, collection_id, runtime=self._runtime)

    async def _allocate_slug(
        self,
        session: AsyncSession,
        user_id: int,
        collection_type: str,
        stem: str,
    ) -> str:
        base = plugin_collection_slug(self._plugin_id, stem)
        for n in range(1, _SLUG_TRIES + 1):
            if n == 1:
                slug = base
            else:
                suffix = f"-{n}"
                slug = (base[: 64 - len(suffix)] + suffix).rstrip("-")
            if not is_valid_slug(slug):
                continue
            try:
                await self._svc.get_by_slug(session, user_id, collection_type, slug)
            except NotFoundError:
                return slug
        raise ConflictError("无法分配插件集合 slug", plugin_id=self._plugin_id)


class PluginEvents:
    """VEVENT：local 走 ``EventWriteService``；generated 走系统通道 ``put``。"""

    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()
        self._collections = CollectionService()
        self._resources = ResourceService(runtime, clock)
        self._writer = EventWriteService(runtime, clock)

    async def get(self, session: AsyncSession, user_id: int, resource_id: int) -> DavResource:
        resource = await self._resources.get_owned(session, user_id, resource_id)
        if resource.component_type != "VEVENT":
            raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)
        return resource

    async def list_occurrence_views(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        default_tzid: str,
    ) -> list[PluginOccurrenceView]:
        """列出授权用户的覆盖后 VEVENT 实例，不包含原始资源内容。"""
        ids = await _owned_calendar_ids(self._collections, session, user_id, collection_ids)
        if not ids:
            return []
        rows = await EventService(self._runtime, self._clock).list_occurrence_views(
            session,
            user_id,
            ids,
            start,
            end,
            component_type=ComponentType.VEVENT,
            default_tzid=default_tzid,
            apply_overlay=True,
        )
        return _plugin_occurrence_views(rows)

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        fields: EventFields,
        *,
        as_writable: bool = False,
        uid: str | None = None,
        external_href: str | None = None,
        external_etag: str | None = None,
    ) -> PutResult:
        """只读日历用系统通道写入。``as_writable=True`` 时 generated 会拒绝。"""
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        effective_uid = uid or new_uid()
        if collection.source_type == "local":
            return await self._writer.create(
                session, user_id, collection_id, fields, _user_meta(user_id), uid=effective_uid
            )
        self._require_generated_calendar(collection)
        raw = from_event_fields(fields, uid=effective_uid, dtstamp=self._clock.now())
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=new_rest_href(),
            raw_data=raw,
            meta=_SYSTEM_JOB,
            external_href=external_href,
            external_etag=external_etag,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        fields: PartialEventFields,
        *,
        as_writable: bool = False,
    ) -> PutResult:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            result = await self._writer.update(
                session, user_id, resource_id, fields, _user_meta(user_id, if_match=resource.etag)
            )
            if not isinstance(result, PutResult):
                return result.original
            return result
        self._require_generated_calendar(collection)
        updated = update_all(resource.raw_data, fields)
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=resource.href,
            raw_data=updated,
            meta=_SYSTEM_JOB,
        )

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        *,
        as_writable: bool = False,
        hard: bool = False,
    ) -> int:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            deleted = await self._writer.delete(
                session, user_id, resource_id, _user_meta(user_id, if_match=resource.etag)
            )
            if isinstance(deleted, int):
                return deleted
            return deleted.sync_seq or 0
        self._require_generated_calendar(collection)
        return await self._resources.delete(
            session,
            resource_id=resource.id,
            meta=_SYSTEM_JOB,
            hard=hard,
        )

    def _require_generated_calendar(self, collection: DavCollection) -> None:
        if collection.type != "calendar":
            raise InvalidPayloadError("集合不是日历", collection_id=collection.id)
        if collection.source_type != "generated":
            self._collections.assert_writable(collection)


class PluginTasks:
    """VTODO：local 走 ``TaskWriteService``；generated 走系统通道 ``put``。"""

    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()
        self._collections = CollectionService()
        self._resources = ResourceService(runtime, clock)
        self._writer = TaskWriteService(runtime, clock)

    async def get(self, session: AsyncSession, user_id: int, resource_id: int) -> DavResource:
        resource = await self._resources.get_owned(session, user_id, resource_id)
        if resource.component_type != "VTODO":
            raise InvalidPayloadError("不是 VTODO", resource_id=resource_id)
        return resource

    async def list_occurrences(
        self,
        session: AsyncSession,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        default_tzid: str,
        user_id: int,
        apply_overlay: bool = True,
        sort_by_default_preset: bool = False,
    ) -> list[PluginOccurrenceView]:
        """列出授权用户的覆盖后 VTODO 实例，并可按默认排序预设排序。"""
        ids = await _owned_calendar_ids(self._collections, session, user_id, collection_ids)
        if not ids:
            return []
        events = EventService(self._runtime, self._clock)
        rows = await TaskService(events).list_occurrences(
            session,
            ids,
            start,
            end,
            default_tzid=default_tzid,
            user_id=user_id,
            apply_overlay=apply_overlay,
        )
        views = _plugin_occurrence_views(rows)
        if not sort_by_default_preset:
            return views
        preset = await TaskSortPresetService().get_default_for_user(session, user_id)
        if preset is None:
            return views
        keys: list[TaskSortKey] = validate_keys(preset.keys)
        if keys:
            views.sort(key=cmp_to_key(lambda left, right: compare_tasks(left, right, keys)))
        return views

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        fields: TaskFields,
        *,
        as_writable: bool = False,
        uid: str | None = None,
        external_href: str | None = None,
        external_etag: str | None = None,
    ) -> PutResult:
        """只读日历用系统通道写入。``as_writable=True`` 时 generated 会拒绝。"""
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        effective_uid = uid or new_uid()
        if collection.source_type == "local":
            return await self._writer.create(
                session, user_id, collection_id, fields, _user_meta(user_id), uid=effective_uid
            )
        self._require_generated_calendar(collection)
        raw = from_task_fields(fields, uid=effective_uid, dtstamp=self._clock.now())
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=new_rest_href(),
            raw_data=raw,
            meta=_SYSTEM_JOB,
            external_href=external_href,
            external_etag=external_etag,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        fields: PartialTaskFields,
        *,
        as_writable: bool = False,
    ) -> PutResult:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            result = await self._writer.update(
                session, user_id, resource_id, fields, _user_meta(user_id, if_match=resource.etag)
            )
            if not isinstance(result, PutResult):
                return result.original
            return result
        self._require_generated_calendar(collection)
        updated = update_all(resource.raw_data, fields)
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=resource.href,
            raw_data=updated,
            meta=_SYSTEM_JOB,
        )

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        *,
        as_writable: bool = False,
        hard: bool = False,
    ) -> int:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            deleted = await self._writer.delete(
                session, user_id, resource_id, _user_meta(user_id, if_match=resource.etag)
            )
            if isinstance(deleted, int):
                return deleted
            return deleted.sync_seq or 0
        self._require_generated_calendar(collection)
        return await self._resources.delete(
            session,
            resource_id=resource.id,
            meta=_SYSTEM_JOB,
            hard=hard,
        )

    def _require_generated_calendar(self, collection: DavCollection) -> None:
        if collection.type != "calendar":
            raise InvalidPayloadError("集合不是日历", collection_id=collection.id)
        if collection.source_type != "generated":
            self._collections.assert_writable(collection)


class PluginContacts:
    """VCARD：local 走 ``ContactWriteService``；generated 走系统通道。"""

    def __init__(self, runtime: RuntimeSettings) -> None:
        self._resources = ResourceService(runtime)
        self._writer = ContactWriteService(self._resources)
        self._collections = CollectionService()

    async def get(self, session: AsyncSession, user_id: int, resource_id: int) -> DavResource:
        resource = await self._resources.get_owned(session, user_id, resource_id)
        if resource.component_type != "VCARD":
            raise NotFoundError("资源不存在", resource_id=resource_id)
        return resource

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        addressbook_id: int,
        fields: ContactFields,
        *,
        as_writable: bool = False,
        uid: str | None = None,
        external_href: str | None = None,
        external_etag: str | None = None,
    ) -> PutResult:
        collection = await self._collections.get_owned(session, user_id, addressbook_id)
        if as_writable:
            self._collections.assert_writable(collection)
        effective_uid = uid or fields.uid or new_uid()
        if collection.source_type == "local":
            local_fields = replace(fields, uid=effective_uid)
            return await self._writer.create(
                session, user_id, addressbook_id, local_fields, _user_meta(user_id)
            )
        self._require_generated_addressbook(collection)
        raw = from_fields(prepare_contact_fields(fields), uid=effective_uid)
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=new_rest_href(addressbook=True),
            raw_data=raw,
            content_type="text/vcard",
            meta=_SYSTEM_JOB,
            external_href=external_href,
            external_etag=external_etag,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        fields: ContactFields,
        *,
        as_writable: bool = False,
    ) -> PutResult:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            return await self._writer.update(
                session, user_id, resource_id, fields, _user_meta(user_id, if_match=resource.etag)
            )
        self._require_generated_addressbook(collection)
        existing = parse_vcard(resource.raw_data)
        raw = patch(
            resource.raw_data,
            prepare_contact_fields(fields, existing_categories=existing.categories),
        )
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=resource.href,
            raw_data=raw,
            content_type=resource.content_type or "text/vcard",
            meta=_SYSTEM_JOB,
        )

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        *,
        as_writable: bool = False,
    ) -> int:
        resource = await self.get(session, user_id, resource_id)
        collection = await self._collections.get_owned(session, user_id, resource.collection_id)
        if as_writable:
            self._collections.assert_writable(collection)
        if collection.source_type == "local":
            return await self._writer.delete(
                session, user_id, resource_id, _user_meta(user_id, if_match=resource.etag)
            )
        self._require_generated_addressbook(collection)
        return await self._resources.delete(session, resource_id=resource.id, meta=_SYSTEM_JOB)

    def _require_generated_addressbook(self, collection: DavCollection) -> None:
        if collection.type != "addressbook":
            raise InvalidPayloadError("不是通讯录", collection_id=collection.id)
        if collection.source_type != "generated":
            self._collections.assert_writable(collection)


class PluginReminders:
    """插件触发注册提醒类型或直接发送已渲染提醒。"""

    def __init__(self, plugin_id: str, runtime: RuntimeSettings) -> None:
        self._plugin_id = plugin_id
        self._runtime = runtime
        self._service = ReminderService()

    async def trigger(
        self,
        session: AsyncSession,
        user_id: int,
        type_id: str,
        variables: Mapping[str, object],
        *,
        event_key: str | None = None,
        tag: str | None = None,
    ) -> int | None:
        """触发插件注册的提醒类型并使用用户模板与类型路由。"""
        if not await PluginUserContext(plugin_id=self._plugin_id, user_id=user_id).is_enabled(
            session
        ):
            raise NotFoundError("插件不存在")
        prefix = f"plugin_{self._plugin_id}_"
        qualified_id = type_id if type_id.startswith(prefix) else f"{prefix}{type_id}"
        definition = self._service_type(qualified_id)
        if definition.owner_plugin_id != self._plugin_id:
            raise InvalidPayloadError("插件只能触发自己登记的提醒类型", type_id=type_id)
        return await self._service.trigger(
            session,
            user_id,
            qualified_id,
            variables,
            event_key=event_key,
            tag=tag,
        )

    async def send_direct(
        self,
        session: AsyncSession,
        user_id: int,
        title: str,
        body: str,
        *,
        tag: str | None = None,
        event_key: str | None = None,
    ) -> int | None:
        """直接发送已渲染内容到用户全局启用的提醒提供商。"""
        if not await PluginUserContext(plugin_id=self._plugin_id, user_id=user_id).is_enabled(
            session
        ):
            raise NotFoundError("插件不存在")
        return await self._service.send_direct(
            session,
            user_id,
            title,
            body,
            source_plugin_id=self._plugin_id,
            tag=tag,
            event_key=event_key,
        )

    @staticmethod
    def _service_type(type_id: str) -> Any:
        """按类型 id 读取已加载的提醒定义。"""
        from meridian.domain.reminders.registry import registered_reminder_types

        definition = registered_reminder_types().get(type_id)
        if definition is None:
            raise InvalidPayloadError("插件提醒类型未登记", type_id=type_id)
        return definition


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginUserContext:
    """绑定单个插件与用户，供请求、同步和后台任务读取该用户的设置。"""

    plugin_id: str
    user_id: int

    async def is_enabled(self, session: AsyncSession) -> bool:
        """核对当前用户和插件的有效启用状态。"""
        from meridian.domain.plugin_settings.service import PluginSettingsService

        return await PluginSettingsService().is_user_enabled(session, self.plugin_id, self.user_id)

    async def get_settings(self, session: AsyncSession) -> dict[str, SettingValue]:
        """读取当前用户的有效插件设置；关闭插件或停用账户后拒绝读取。"""
        from meridian.domain.plugin_settings.service import PluginSettingsService

        return await PluginSettingsService().get_user_values(session, self.plugin_id, self.user_id)


class PluginHost:
    """按插件 id + 当前 ``RuntimeSettings`` 组装门面；不要缓存到进程级 Context。"""

    def __init__(
        self,
        plugin_id: str,
        runtime: RuntimeSettings,
        clock: Clock | None = None,
    ) -> None:
        self.plugin_id = plugin_id
        self.runtime = runtime
        self.collections = PluginCollections(plugin_id, runtime)
        self.events = PluginEvents(runtime, clock)
        self.tasks = PluginTasks(runtime, clock)
        self.contacts = PluginContacts(runtime)
        self.time_records = TimeRecordService()
        self.resources = ResourceService(runtime, clock)
        self.reminders = PluginReminders(plugin_id, runtime)

    def for_user(self, user_id: int) -> PluginUserContext:
        """绑定宿主已经认证的用户或从已启用用户分页取得的 ID。"""
        return PluginUserContext(plugin_id=self.plugin_id, user_id=user_id)

    async def list_enabled_user_ids(
        self, session: AsyncSession, *, before_id: int | None = None, limit: int = 50
    ) -> list[int]:
        """按 ID 降序读取启用用户。续页传入上页最后一个 ID。"""
        from meridian.domain.plugin_settings.service import PluginSettingsService

        return await PluginSettingsService().list_enabled_user_ids(
            session, self.plugin_id, before_id=before_id, limit=limit
        )


def plugin_host(
    plugin_id: str,
    runtime: RuntimeSettings,
    clock: Clock | None = None,
) -> PluginHost:
    return PluginHost(plugin_id, runtime, clock)
