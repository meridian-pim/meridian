"""Highlights 派生日历对账。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：ensure 可能插入 Highlights 集合；对账经 ResourceService.put /
delete(hard=True) 写入 generated 资源与 collection_changes，不写
resource_versions。系统通道 WriteMeta(actor_type=system, source=job)。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.logging import get_logger
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactDate, ContactIndex
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.types import ActorType, ChangeSource, CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.highlights.rules import (
    DEFAULT_TEMPLATES,
    HIGHLIGHT_TEMPLATE_VARIABLES,
    DateInput,
    HighlightTarget,
    build_targets,
)
from meridian.domain.reminders.templates import (
    ReminderTemplateError,
    render_template,
    validate_template,
)
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.service import TagService
from meridian.formats.ical.build import build_highlight_calendar, canonical_without_dtstamp

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class _UserHighlightSettings:
    """解析后的用户 Highlights 窗口和模板。"""

    past_window_years: int
    future_window_years: int
    templates: dict[str, dict[str, str]]

    def as_dict(self) -> dict[str, object]:
        """转换为 REST 与 JSONB 使用的普通对象。"""
        return {
            "past_window_years": self.past_window_years,
            "future_window_years": self.future_window_years,
            "templates": {kind: dict(template) for kind, template in self.templates.items()},
        }


class HighlightsService:
    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock
        self._collections = CollectionService()
        self._resources = ResourceService(runtime, clock)
        self._tags = TagService()

    def _now(self) -> datetime:
        return (self._clock or get_clock()).now()

    def _today_in(self, tzid: str) -> date:
        return (self._clock or get_clock()).today_in(tzid)

    def _meta(self) -> WriteMeta:
        return WriteMeta(actor_type=ActorType.SYSTEM, source=ChangeSource.JOB)

    async def ensure_collection(self, session: AsyncSession, user_id: int) -> DavCollection:
        """补建存量用户的 Highlights 集合。只 flush。"""
        collection = await self._collections.ensure_highlights(session, user_id, self._runtime)
        if collection.source_type != SourceType.GENERATED:
            raise ConflictError(
                "Highlights slug 不是 generated 集合",
                slug=collection.slug,
                source_type=collection.source_type,
            )
        return collection

    async def get_user_settings(self, session: AsyncSession, user_id: int) -> dict[str, object]:
        """返回当前用户的 Highlights 配置及可恢复的默认值。"""
        user = await session.get(User, user_id)
        if user is None:
            raise NotFoundError("找不到当前用户")
        return {
            "values": self._user_settings_values(user).as_dict(),
            "defaults": self._default_settings_values().as_dict(),
            "variables": [
                {"name": name, "description": description}
                for name, description in HIGHLIGHT_TEMPLATE_VARIABLES
            ],
        }

    async def update_user_settings(
        self,
        session: AsyncSession,
        user_id: int,
        settings: Mapping[str, object],
    ) -> dict[str, object]:
        """保存用户 Highlights 配置并排入该用户的日历重算任务。"""
        user = await session.get(User, user_id)
        if user is None:
            raise NotFoundError("找不到当前用户")
        self._validate_user_settings_payload(settings)
        user.highlight_settings = dict(settings)
        values = self._user_settings_values(user).as_dict()
        user.highlight_settings = values
        await session.flush()

        from meridian.domain.highlights.hooks import enqueue_user_reconcile

        await enqueue_user_reconcile(
            session,
            user_id=user_id,
            settings=values,
            runtime=self._runtime,
        )
        log.info(
            "meridian.highlights.user_settings_updated",
            user_id=user_id,
            past_window_years=values["past_window_years"],
            future_window_years=values["future_window_years"],
        )
        return await self.get_user_settings(session, user_id)

    def _validate_user_settings_payload(self, settings: Mapping[str, object]) -> None:
        """校验用户提交的模板表达式并给出可定位的字段错误。"""
        raw_templates = settings.get("templates")
        if not isinstance(raw_templates, Mapping):
            raise InvalidPayloadError("Highlights templates 必须是对象")
        allowed_variables = tuple(name for name, _description in HIGHLIGHT_TEMPLATE_VARIABLES)
        for kind, default_template in DEFAULT_TEMPLATES.items():
            raw_template = raw_templates.get(kind)
            if not isinstance(raw_template, Mapping):
                raise InvalidPayloadError("Highlights 模板必须是对象", field=f"templates.{kind}")
            for key in default_template:
                value = raw_template.get(key)
                if not isinstance(value, str) or (key == "summary_template" and not value.strip()):
                    raise InvalidPayloadError(
                        "Highlights 标题模板不能为空"
                        if key == "summary_template"
                        else "模板必须是文本",
                        field=f"templates.{kind}.{key}",
                    )
                try:
                    validate_template(value, allowed_variables=allowed_variables)
                except ReminderTemplateError as exc:
                    raise InvalidPayloadError(
                        str(exc),
                        field=f"templates.{kind}.{key}",
                    ) from exc
                if key == "summary_template":
                    try:
                        rendered = render_template(
                            value,
                            {
                                "name": "小明",
                                "event_name": "生日",
                                "event_date": "2025-01-01",
                                "event_year": 2025,
                                "origin_year": 1995,
                                "origin_label": "出生年份",
                                "elapsed_years": 30,
                                "occurrence": "30周年",
                                "leap_day_note": "",
                            },
                            allowed_variables=allowed_variables,
                        )
                    except ReminderTemplateError as exc:
                        raise InvalidPayloadError(
                            str(exc),
                            field=f"templates.{kind}.{key}",
                        ) from exc
                    if not rendered.strip():
                        raise InvalidPayloadError(
                            "标题模板渲染后不能为空",
                            field=f"templates.{kind}.{key}",
                        )

    async def reconcile_contact(self, session: AsyncSession, contact_resource_id: int) -> None:
        """按差集重算一名联系人的派生事件。只 flush。

        联系人缺失或已软删 → 其派生事件全部硬删除。
        """
        contact = await session.get(DavResource, contact_resource_id)
        if contact is None or contact.deleted_at is not None:
            await self._delete_generated_from(session, contact_resource_id)
            return
        parent = await self._collections.get(session, contact.collection_id)
        user = await session.get(User, parent.user_id)
        highlights = await self.ensure_collection(session, parent.user_id)
        dates = list(
            (
                await session.scalars(
                    select(ContactDate)
                    .where(ContactDate.resource_id == contact.id)
                    .order_by(ContactDate.position, ContactDate.id)
                )
            ).all()
        )
        index = await session.get(ContactIndex, contact.id)
        display_name = (index.display_name if index is not None else None) or ""
        tags = await self._tags.list_for_resource(session, contact.id)
        tzid = user.default_tzid if user is not None else self._runtime.users.default_tzid
        user_settings = self._user_settings_values(user)
        targets = build_targets(
            contact_uid=contact.uid or "",
            display_name=display_name,
            dates=[
                DateInput(
                    kind=row.kind,
                    label=row.label,
                    year=row.year,
                    month=row.month,
                    day=row.day,
                )
                for row in dates
            ],
            tag_names=[tag.display_name for tag in tags],
            today=self._today_in(tzid),
            past_years=user_settings.past_window_years,
            future_years=user_settings.future_window_years,
            templates=user_settings.templates,
        )
        existing = await self._list_generated_from(session, contact.id)
        await self._apply_targets(
            session,
            highlights_id=highlights.id,
            contact_id=contact.id,
            targets=targets,
            existing=existing,
        )

    async def reconcile_user(self, session: AsyncSession, user_id: int) -> None:
        """全量对账一名用户：补建集合、重算全部联系人、清理孤儿。只 flush。"""
        highlights = await self.ensure_collection(session, user_id)
        user = await session.get(User, user_id)
        user_settings = self._user_settings_values(user)
        tzid = user.default_tzid if user is not None else self._runtime.users.default_tzid
        today = self._today_in(tzid)
        contacts = list(
            (
                await session.scalars(
                    select(DavResource)
                    .join(DavCollection, DavCollection.id == DavResource.collection_id)
                    .where(
                        DavCollection.user_id == user_id,
                        DavCollection.type == CollectionType.ADDRESSBOOK,
                        DavCollection.deleted_at.is_(None),
                        DavResource.deleted_at.is_(None),
                    )
                    .order_by(DavResource.id)
                )
            ).all()
        )
        if contacts:
            contact_ids = [contact.id for contact in contacts]
            dates_by = await self._dates_by_resource(session, contact_ids)
            indexes = {
                row.resource_id: row
                for row in (
                    await session.scalars(
                        select(ContactIndex).where(ContactIndex.resource_id.in_(contact_ids))
                    )
                ).all()
            }
            tags_by = await self._tags.list_for_resources(session, contact_ids)
            generated_by: dict[int, list[DavResource]] = defaultdict(list)
            for row in await self._list_generated_from_many(session, contact_ids):
                if row.generated_from_id is not None:
                    generated_by[row.generated_from_id].append(row)
            for contact in contacts:
                index = indexes.get(contact.id)
                display_name = (index.display_name if index is not None else None) or ""
                tags = tags_by.get(contact.id, [])
                dates = dates_by.get(contact.id, [])
                targets = build_targets(
                    contact_uid=contact.uid or "",
                    display_name=display_name,
                    dates=[
                        DateInput(
                            kind=row.kind,
                            label=row.label,
                            year=row.year,
                            month=row.month,
                            day=row.day,
                        )
                        for row in dates
                    ],
                    tag_names=[tag.display_name for tag in tags],
                    today=today,
                    past_years=user_settings.past_window_years,
                    future_years=user_settings.future_window_years,
                    templates=user_settings.templates,
                )
                await self._apply_targets(
                    session,
                    highlights_id=highlights.id,
                    contact_id=contact.id,
                    targets=targets,
                    existing=generated_by.get(contact.id, []),
                )
        await self._purge_orphans(session, highlights.id)

    def _default_settings_values(self) -> _UserHighlightSettings:
        """组合服务端 Highlights 窗口默认值与内置模板。"""
        return _UserHighlightSettings(
            past_window_years=self._runtime.highlights.past_window_years,
            future_window_years=self._runtime.highlights.future_window_years,
            templates={kind: dict(template) for kind, template in DEFAULT_TEMPLATES.items()},
        )

    def _user_settings_values(self, user: User | None) -> _UserHighlightSettings:
        """读取并校验用户配置；未覆盖的字段沿用实例默认值。"""
        defaults = self._default_settings_values()
        if user is None:
            return defaults
        config = user.highlight_settings
        if not isinstance(config, Mapping):
            raise RuntimeError(f"用户 {user.id} 的 Highlights 配置不是对象")

        years: dict[str, int] = {}
        for key in ("past_window_years", "future_window_years"):
            default = getattr(defaults, key)
            value = config.get(key, default)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 50:
                raise RuntimeError(f"用户 {user.id} 的 Highlights 配置 {key} 必须是 0 到 50 的整数")
            years[key] = value

        raw_templates = config.get("templates", {})
        if not isinstance(raw_templates, Mapping):
            raise RuntimeError(f"用户 {user.id} 的 Highlights templates 配置不是对象")
        templates: dict[str, dict[str, str]] = {}
        allowed_variables = tuple(name for name, _description in HIGHLIGHT_TEMPLATE_VARIABLES)
        for kind, default_template in DEFAULT_TEMPLATES.items():
            raw_template = raw_templates.get(kind, {})
            if not isinstance(raw_template, Mapping):
                raise RuntimeError(f"用户 {user.id} 的 Highlights {kind} 模板不是对象")
            template: dict[str, str] = {}
            for key, default in default_template.items():
                value = raw_template.get(key, default)
                if not isinstance(value, str):
                    raise RuntimeError(f"用户 {user.id} 的 Highlights {kind}.{key} 必須是文本")
                try:
                    validate_template(value, allowed_variables=allowed_variables)
                except ReminderTemplateError as exc:
                    raise RuntimeError(
                        f"用户 {user.id} 的 Highlights {kind}.{key} 模板无效：{exc}"
                    ) from exc
                template[key] = value
            templates[kind] = template
        return _UserHighlightSettings(
            past_window_years=years["past_window_years"],
            future_window_years=years["future_window_years"],
            templates=templates,
        )

    async def reconcile_all(self, session: AsyncSession) -> None:
        """对全部存活用户对账。单用户失败只记日志，不中断整批。只 flush。"""
        user_ids = list(
            (
                await session.scalars(
                    select(User.id).where(User.deleted_at.is_(None)).order_by(User.id)
                )
            ).all()
        )
        failed = 0
        for user_id in user_ids:
            try:
                await self.reconcile_user(session, user_id)
            except Exception:
                failed += 1
                log.exception("meridian.highlights.user_failed", user_id=user_id)
        log.info(
            "meridian.highlights.reconcile_all.done",
            users=len(user_ids),
            failed=failed,
        )

    async def _apply_targets(
        self,
        session: AsyncSession,
        *,
        highlights_id: int,
        contact_id: int,
        targets: tuple[HighlightTarget, ...],
        existing: list[DavResource],
    ) -> None:
        existing_by_href = {row.href: row for row in existing}
        wanted = {item.href for item in targets}
        meta = self._meta()
        dtstamp = self._now()
        for target in targets:
            raw = build_highlight_calendar(
                uid=target.uid,
                summary=target.summary,
                description=target.description,
                day=target.day,
                categories=target.categories,
                contact_uid=target.contact_uid,
                dtstamp=dtstamp,
            )
            current = existing_by_href.get(target.href)
            if current is not None and canonical_without_dtstamp(raw) == canonical_without_dtstamp(
                current.raw_data
            ):
                continue
            await self._resources.put(
                session,
                collection_id=highlights_id,
                href=target.href,
                raw_data=raw,
                generated_from_id=contact_id,
                generated_kind=target.generated_kind,
                meta=meta,
                loaded=current,
                skip_lookup=True,
            )
        for href, resource in existing_by_href.items():
            if href in wanted:
                continue
            await self._resources.delete(session, resource_id=resource.id, meta=meta, hard=True)

    async def _list_generated_from(
        self, session: AsyncSession, contact_id: int
    ) -> list[DavResource]:
        return await self._list_generated_from_many(session, [contact_id])

    async def _list_generated_from_many(
        self, session: AsyncSession, contact_ids: list[int]
    ) -> list[DavResource]:
        if not contact_ids:
            return []
        stmt = (
            select(DavResource)
            .where(
                DavResource.generated_from_id.in_(contact_ids),
                DavResource.deleted_at.is_(None),
            )
            .order_by(DavResource.id)
        )
        return list((await session.scalars(stmt)).all())

    async def _dates_by_resource(
        self, session: AsyncSession, contact_ids: list[int]
    ) -> dict[int, list[ContactDate]]:
        grouped: dict[int, list[ContactDate]] = defaultdict(list)
        if not contact_ids:
            return grouped
        rows = list(
            (
                await session.scalars(
                    select(ContactDate)
                    .where(ContactDate.resource_id.in_(contact_ids))
                    .order_by(ContactDate.resource_id, ContactDate.position, ContactDate.id)
                )
            ).all()
        )
        for row in rows:
            grouped[row.resource_id].append(row)
        return grouped

    async def _delete_generated_from(self, session: AsyncSession, contact_id: int) -> None:
        meta = self._meta()
        for resource in await self._list_generated_from(session, contact_id):
            await self._resources.delete(session, resource_id=resource.id, meta=meta, hard=True)

    async def _purge_orphans(self, session: AsyncSession, highlights_id: int) -> None:
        source = aliased(DavResource)
        live_source = (
            select(source.id)
            .where(source.id == DavResource.generated_from_id, source.deleted_at.is_(None))
            .exists()
        )
        stmt = select(DavResource).where(
            DavResource.collection_id == highlights_id,
            DavResource.deleted_at.is_(None),
            DavResource.source_type == SourceType.GENERATED,
            or_(
                DavResource.generated_from_id.is_(None),
                ~live_source,
            ),
        )
        meta = self._meta()
        orphans = list((await session.scalars(stmt)).all())
        for resource in orphans:
            await self._resources.delete(session, resource_id=resource.id, meta=meta, hard=True)
