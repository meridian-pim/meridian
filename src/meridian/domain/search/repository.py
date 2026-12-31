"""搜索查询拼装。只拼 SQLAlchemy，不含 HTTP。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    DateTime,
    Text,
    and_,
    cast,
    exists,
    false,
    func,
    literal,
    literal_column,
    null,
    or_,
    select,
    text,
    union_all,
)
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement, CompoundSelect, Select, Subquery

from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactEmail, ContactIndex, ContactPhone
from meridian.db.models.resource import DavResource
from meridian.db.models.tag import ResourceTag, Tag
from meridian.db.models.time_record import TimeRecord
from meridian.db.types import CollectionType, ComponentType, OverlayKind, SourceType
from meridian.domain.search.schemas import (
    CONTACT_RECENCY,
    KIND_CONTACT,
    KIND_EVENT,
    KIND_TASK,
    KIND_TIME_RECORD,
    RECENCY_HALFLIFE_DAYS,
    TYPE_WEIGHT,
    UNDATED_RECENCY,
    W_FTS,
    W_RECENCY,
    W_TRGM,
    W_TYPE,
    SearchHit,
    SearchQuery,
    like_contains,
)

_SIMPLE: ColumnElement[str] = literal_column("'simple'")


class SearchRepository:
    async def fetch(self, session: AsyncSession, params: SearchQuery) -> list[SearchHit]:
        """执行排好序的搜索。只查询，不 flush、不 commit。"""
        stmt = self.ranked_select(params)
        if stmt is None:
            return []
        rows = (await session.execute(stmt)).all()
        return [_row_to_hit(row) for row in rows]

    async def explain(self, session: AsyncSession, stmt: Select[Any] | CompoundSelect[Any]) -> str:
        """对主查询跑 EXPLAIN。只查询，不 flush、不 commit。"""
        connection = await session.connection()
        compiled = stmt.compile(
            dialect=connection.dialect,
            compile_kwargs={"literal_binds": True, "render_postcompile": True},
        )
        result = await session.execute(text("EXPLAIN " + str(compiled)))
        return "\n".join(row[0] for row in result.all())

    def ranked_select(self, params: SearchQuery) -> Select[Any] | None:
        parts = self._kind_selects(params)
        if not parts:
            return None
        combined: Select[Any] | CompoundSelect[Any] = (
            parts[0] if len(parts) == 1 else union_all(*parts)
        )
        inner = combined.subquery("search_hits")
        stmt = select(inner)
        if params.cursor_score is not None and params.cursor_id is not None:
            tiebreaker = and_(
                inner.c.score == params.cursor_score,
                inner.c.resource_id < params.cursor_id,
            )
            if params.cursor_kind is not None:
                tiebreaker = or_(
                    and_(
                        inner.c.score == params.cursor_score,
                        inner.c.resource_id == params.cursor_id,
                        inner.c.kind < params.cursor_kind,
                    ),
                    and_(
                        inner.c.score == params.cursor_score,
                        inner.c.resource_id < params.cursor_id,
                    ),
                )
            stmt = stmt.where(or_(inner.c.score < params.cursor_score, tiebreaker))
        return stmt.order_by(
            inner.c.score.desc(), inner.c.resource_id.desc(), inner.c.kind.desc()
        ).limit(params.limit + 1)

    def calendar_select(self, params: SearchQuery, kind: str) -> Select[Any] | CompoundSelect[Any]:
        parts = self._calendar_kind_parts(params, kind)
        return parts[0] if len(parts) == 1 else union_all(*parts)

    def contact_select(self, params: SearchQuery) -> Select[Any]:
        return self._contact_select(params)

    def time_record_select(self, params: SearchQuery) -> Select[Any]:
        return self._time_record_select(params)

    def _kind_selects(self, params: SearchQuery) -> list[Select[Any]]:
        parts: list[Select[Any]] = []
        if KIND_EVENT in params.kinds:
            parts.extend(self._calendar_kind_parts(params, KIND_EVENT))
        if KIND_TASK in params.kinds:
            parts.extend(self._calendar_kind_parts(params, KIND_TASK))
        if KIND_CONTACT in params.kinds:
            parts.append(self._contact_select(params))
        if KIND_TIME_RECORD in params.kinds:
            parts.append(self._time_record_select(params))
        return parts

    def _calendar_kind_parts(self, params: SearchQuery, kind: str) -> list[Select[Any]]:
        component = ComponentType.VEVENT if kind == KIND_EVENT else ComponentType.VTODO
        parts = [self._calendar_select(params, kind=kind, component=component, undated_only=False)]
        if kind == KIND_TASK and params.has_time_range:
            parts.append(
                self._calendar_select(params, kind=kind, component=component, undated_only=True)
            )
        return parts

    def _calendar_select(
        self,
        params: SearchQuery,
        *,
        kind: str,
        component: str,
        undated_only: bool,
    ) -> Select[Any]:
        timed = params.has_time_range and not undated_only
        occ: Subquery | None = None
        instance_start: Any = CalendarIndex.dtstart_utc
        if timed:
            occ = _best_occurrence_subq(params)
            instance_start = occ.c.instance_start
        stmt = (
            select(
                *_hit_columns(
                    kind=kind,
                    resource_id=CalendarIndex.resource_id,
                    collection_id=CalendarIndex.collection_id,
                    uid=DavResource.uid,
                    summary=CalendarIndex.summary,
                    snippet=_snippet(CalendarIndex.summary, params.query),
                    search_vector=CalendarIndex.search_vector,
                    trgm_text=CalendarIndex.summary,
                    instance_start=instance_start,
                    status=CalendarIndex.status,
                    priority=CalendarIndex.priority,
                    source_type=DavResource.source_type,
                    params=params,
                )
            )
            .select_from(CalendarIndex)
            .join(DavCollection, DavCollection.id == CalendarIndex.collection_id)
            .join(DavResource, DavResource.id == CalendarIndex.resource_id)
        )
        if occ is not None:
            stmt = stmt.join(occ, occ.c.resource_id == CalendarIndex.resource_id)
        stmt = stmt.where(
            CalendarIndex.component_type == component,
            *_collection_scope(
                params.user_id,
                collection_type=CollectionType.CALENDAR,
                collection_ids=params.calendars,
                source=params.source,
            ),
            *_tag_clauses(CalendarIndex.resource_id, params),
        )
        statuses = params.statuses or (() if params.status is None else (params.status,))
        if statuses:
            status_matches: list[ColumnElement[bool]] = []
            for status_value in statuses:
                status_match = CalendarIndex.status == status_value
                if params.apply_overlay:
                    status_match = or_(status_match, _overlay_patch_status(params, status_value))
                status_matches.append(status_match)
            stmt = stmt.where(or_(*status_matches))
        priority_clause = _priority_clause(params)
        if priority_clause is not None:
            stmt = stmt.where(priority_clause)
        keyword = _calendar_keyword(params)
        if keyword is not None:
            stmt = stmt.where(keyword)
        if undated_only:
            stmt = stmt.where(CalendarIndex.dtstart_utc.is_(None))
            due_in_window: ColumnElement[bool] = CalendarIndex.due_utc.is_(None)
            if params.start is not None or params.end is not None:
                ranged: ColumnElement[bool] = CalendarIndex.due_utc.is_not(None)
                if params.start is not None:
                    ranged = and_(ranged, CalendarIndex.due_utc >= params.start)
                if params.end is not None:
                    ranged = and_(ranged, CalendarIndex.due_utc < params.end)
                due_in_window = or_(CalendarIndex.due_utc.is_(None), ranged)
            stmt = stmt.where(due_in_window)
        return stmt

    def _contact_select(self, params: SearchQuery) -> Select[Any]:
        stmt = (
            select(
                *_hit_columns(
                    kind=KIND_CONTACT,
                    resource_id=ContactIndex.resource_id,
                    collection_id=ContactIndex.collection_id,
                    uid=DavResource.uid,
                    summary=ContactIndex.display_name,
                    snippet=_snippet(ContactIndex.display_name, params.query),
                    search_vector=ContactIndex.search_vector,
                    trgm_text=ContactIndex.display_name,
                    instance_start=cast(null(), DateTime(timezone=True)),
                    status=cast(null(), Text),
                    priority=cast(null(), CalendarIndex.priority.type),
                    source_type=DavResource.source_type,
                    params=params,
                )
            )
            .select_from(ContactIndex)
            .join(DavCollection, DavCollection.id == ContactIndex.collection_id)
            .join(DavResource, DavResource.id == ContactIndex.resource_id)
            .where(
                *_collection_scope(
                    params.user_id,
                    collection_type=CollectionType.ADDRESSBOOK,
                    collection_ids=params.addressbooks,
                    source=params.source,
                ),
                *_tag_clauses(ContactIndex.resource_id, params),
            )
        )
        keyword = _contact_keyword(params)
        if keyword is not None:
            stmt = stmt.where(keyword)
        return stmt

    def _time_record_select(self, params: SearchQuery) -> Select[Any]:
        summary = func.coalesce(
            func.nullif(func.trim(TimeRecord.description), ""),
            TimeRecord.linked_summary if params.include_time_snapshots else "",
        )
        trgm_text = func.coalesce(
            TimeRecord.description,
            TimeRecord.linked_summary if params.include_time_snapshots else "",
            "",
        )
        stmt = (
            select(
                *_hit_columns(
                    kind=KIND_TIME_RECORD,
                    resource_id=TimeRecord.id,
                    collection_id=literal(0),
                    uid=cast(null(), Text),
                    summary=summary,
                    snippet=_snippet(trgm_text, params.query),
                    search_vector=cast(null(), CalendarIndex.search_vector.type),
                    trgm_text=trgm_text,
                    instance_start=TimeRecord.started_at,
                    status=cast(null(), Text),
                    priority=cast(null(), CalendarIndex.priority.type),
                    source_type=cast(null(), Text),
                    params=params,
                )
            )
            .select_from(TimeRecord)
            .where(TimeRecord.user_id == params.user_id)
        )
        keyword = _time_record_keyword(params.query, params.include_time_snapshots)
        if keyword is not None:
            stmt = stmt.where(keyword)
        if params.start is not None and params.end is not None:
            stmt = stmt.where(
                TimeRecord.started_at < params.end,
                or_(TimeRecord.ended_at.is_(None), TimeRecord.ended_at > params.start),
            )
        elif params.start is not None:
            stmt = stmt.where(
                or_(TimeRecord.ended_at.is_(None), TimeRecord.ended_at > params.start)
            )
        elif params.end is not None:
            stmt = stmt.where(TimeRecord.started_at < params.end)
        return stmt


def _collection_scope(
    user_id: int,
    *,
    collection_type: str,
    collection_ids: tuple[int, ...] | None,
    source: str | None,
) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [
        DavCollection.user_id == user_id,
        DavCollection.deleted_at.is_(None),
        DavCollection.type == collection_type,
    ]
    if collection_ids is not None:
        if not collection_ids:
            clauses.append(false())
        else:
            clauses.append(DavCollection.id.in_(collection_ids))
    if source is not None:
        clauses.append(DavCollection.source_type == source)
        clauses.append(DavResource.source_type == source)
    return clauses


def _priority_clause(params: SearchQuery) -> ColumnElement[bool] | None:
    col = CalendarIndex.priority
    parts: list[ColumnElement[bool]] = []
    if params.priority is not None:
        parts.append(col == params.priority)
    if params.priority_bands:
        band_clauses: list[ColumnElement[bool]] = []
        for band in params.priority_bands:
            if band == "high":
                band_clauses.append(and_(col >= 1, col <= 4))
            elif band == "medium":
                band_clauses.append(col == 5)
            elif band == "low":
                band_clauses.append(and_(col >= 6, col <= 9))
            elif band == "none":
                band_clauses.append(or_(col.is_(None), col == 0))
        if band_clauses:
            parts.append(or_(*band_clauses))
    lo, hi = params.priority_min, params.priority_max
    if lo is not None or hi is not None:
        if lo is not None and hi is not None and lo > hi:
            parts.append(false())
        elif lo == 0 and hi == 0:
            parts.append(or_(col.is_(None), col == 0))
        else:
            ranged: list[ColumnElement[bool]] = []
            if lo is not None:
                ranged.append(col >= lo)
            if hi is not None:
                ranged.append(col <= hi)
            clause = and_(*ranged)
            if (lo is None or lo <= 0) and (hi is None or hi >= 0):
                parts.append(or_(col.is_(None), clause))
            else:
                parts.append(clause)
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else and_(*parts)


def _tag_clauses(resource_id: Any, params: SearchQuery) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []
    if params.tags_any:
        clauses.append(resource_id.in_(_tags_any_select(params.user_id, params.tags_any)))
    if params.tags_all:
        clauses.append(
            resource_id.in_(_tags_all_select(params.user_id, params.tags_all, len(params.tags_all)))
        )
    if params.tags_not:
        clauses.append(~_tag_exists(resource_id, params.user_id, params.tags_not))
    return clauses


def _tags_any_select(user_id: int, names: Sequence[str]) -> Select[tuple[int]]:
    return (
        select(ResourceTag.resource_id)
        .join(Tag, Tag.id == ResourceTag.tag_id)
        .where(Tag.user_id == user_id, Tag.name.in_(names))
    )


def _tags_all_select(user_id: int, names: Sequence[str], count: int) -> Select[tuple[int]]:
    return (
        select(ResourceTag.resource_id)
        .join(Tag, Tag.id == ResourceTag.tag_id)
        .where(Tag.user_id == user_id, Tag.name.in_(names))
        .group_by(ResourceTag.resource_id)
        .having(func.count(func.distinct(Tag.name)) == count)
    )


def _tag_exists(resource_id: Any, user_id: int, names: Sequence[str]) -> ColumnElement[bool]:
    return exists(
        select(literal(1))
        .select_from(ResourceTag)
        .join(Tag, Tag.id == ResourceTag.tag_id)
        .where(
            ResourceTag.resource_id == resource_id,
            Tag.user_id == user_id,
            Tag.name.in_(names),
        )
    )


def _best_occurrence_subq(params: SearchQuery) -> Subquery:
    stmt = (
        select(
            CalendarOccurrence.resource_id.label("resource_id"),
            func.min(CalendarOccurrence.instance_start).label("instance_start"),
        )
        .join(DavCollection, DavCollection.id == CalendarOccurrence.collection_id)
        .where(
            DavCollection.user_id == params.user_id,
            DavCollection.deleted_at.is_(None),
            CalendarOccurrence.is_cancelled.is_(False),
            _occurrence_overlap(params.start, params.end),
        )
        .group_by(CalendarOccurrence.resource_id)
    )
    if params.calendars is not None:
        if not params.calendars:
            stmt = stmt.where(false())
        else:
            stmt = stmt.where(CalendarOccurrence.collection_id.in_(params.calendars))
    return stmt.subquery("occ_window")


def _occurrence_overlap(start: Any, end: Any) -> ColumnElement[bool]:
    overlap = CalendarOccurrence.instance_range.op("&&")(func.tstzrange(start, end, "[)"))
    zero_length = and_(CalendarOccurrence.instance_start == CalendarOccurrence.instance_end)
    if start is not None:
        zero_length = and_(zero_length, CalendarOccurrence.instance_start >= start)
    if end is not None:
        zero_length = and_(zero_length, CalendarOccurrence.instance_start < end)
    return or_(overlap, zero_length)


def _tsquery(query: str) -> ColumnElement[Any]:
    return func.websearch_to_tsquery(_SIMPLE, query)


def _calendar_keyword(params: SearchQuery) -> ColumnElement[bool] | None:
    query = params.query
    if query is None:
        return None
    fts = CalendarIndex.search_vector.op("@@")(_tsquery(query))
    trgm = CalendarIndex.summary.ilike(like_contains(query), escape="\\")
    if not params.apply_overlay:
        return or_(fts, trgm)
    return or_(fts, trgm, _overlay_patch_keyword(params, query))


def _overlay_patch_text_match(query: str) -> ColumnElement[bool]:
    pattern = like_contains(query)
    fields = ("summary", "description", "location", "status")
    return or_(
        *(CalendarOverlay.patch.op("->>")(name).ilike(pattern, escape="\\") for name in fields)
    )


def _overlay_patch_keyword(params: SearchQuery, query: str) -> ColumnElement[bool]:
    return exists(
        select(literal(1)).where(
            CalendarOverlay.user_id == params.user_id,
            CalendarOverlay.collection_id == CalendarIndex.collection_id,
            CalendarOverlay.uid == DavResource.uid,
            CalendarOverlay.kind == OverlayKind.PATCH,
            DavCollection.source_type != SourceType.LOCAL,
            _overlay_patch_text_match(query),
        )
    )


def _overlay_patch_status(params: SearchQuery, status: str) -> ColumnElement[bool]:
    return exists(
        select(literal(1)).where(
            CalendarOverlay.user_id == params.user_id,
            CalendarOverlay.collection_id == CalendarIndex.collection_id,
            CalendarOverlay.uid == DavResource.uid,
            CalendarOverlay.kind == OverlayKind.PATCH,
            DavCollection.source_type != SourceType.LOCAL,
            CalendarOverlay.patch.op("->>")("status") == status,
        )
    )


def _time_record_keyword(query: str | None, include_snapshot: bool) -> ColumnElement[bool] | None:
    if query is None:
        return None
    pattern = like_contains(query)
    if not include_snapshot:
        return TimeRecord.description.ilike(pattern, escape="\\")
    return or_(
        TimeRecord.description.ilike(pattern, escape="\\"),
        TimeRecord.linked_summary.ilike(pattern, escape="\\"),
    )


def _contact_keyword(params: SearchQuery) -> ColumnElement[bool] | None:
    clauses: list[ColumnElement[bool]] = []
    query = params.query
    if query is not None:
        pattern = like_contains(query)
        folded = query.casefold()
        clauses.append(ContactIndex.search_vector.op("@@")(_tsquery(query)))
        clauses.append(ContactIndex.display_name.ilike(pattern, escape="\\"))
        clauses.append(ContactIndex.organization.ilike(pattern, escape="\\"))
        clauses.append(ContactIndex.notes.ilike(pattern, escape="\\"))
        clauses.append(cast(ContactIndex.custom_fields, Text).ilike(pattern, escape="\\"))
        email_eq = exists(
            select(literal(1)).where(
                ContactEmail.resource_id == ContactIndex.resource_id,
                func.lower(ContactEmail.value) == folded,
            )
        )
        email_like = exists(
            select(literal(1)).where(
                ContactEmail.resource_id == ContactIndex.resource_id,
                ContactEmail.value.ilike(pattern, escape="\\"),
            )
        )
        clauses.extend((email_eq, email_like))
    if params.phone_suffix is not None:
        # gin_trgm_ops on value_digits：与 ContactRepository.find_by_phone_suffix 相同的 LIKE 后缀。
        clauses.append(
            exists(
                select(literal(1)).where(
                    ContactPhone.resource_id == ContactIndex.resource_id,
                    ContactPhone.value_digits.like("%" + params.phone_suffix),
                )
            )
        )
    if not clauses:
        return None
    return or_(*clauses)


def _snippet(text_col: Any, query: str | None) -> Any:
    if query is None:
        return text_col.label("snippet")
    # 仅截取命中上下文。由调用端以纯文本展示，保留用户原文中的尖括号。
    return func.ts_headline(
        _SIMPLE, func.coalesce(text_col, ""), _tsquery(query), 'StartSel="", StopSel=""'
    ).label("snippet")


def _score_expression(
    *,
    search_vector: Any,
    trgm_text: Any,
    instance_start: Any,
    kind: str,
    params: SearchQuery,
) -> ColumnElement[Any]:
    """相关性公式：

    score = w_fts * ts_rank(search_vector, query)
          + w_trgm * greatest(trgm_similarity, 0)
          + w_recency * recency
          + w_type * type_weight

    w_fts=1.0, w_trgm=0.8, w_recency=0.3, w_type=0.1
    type_weight: event=1.0, task=0.9, contact=0.8
    recency: 有 instance_start 时 exp(-abs(days from now)/30)；联系人 / 无日期待办为 0.5。
    """
    if params.query is None:
        fts_rank: ColumnElement[Any] = literal(0.0)
        trgm_sim: ColumnElement[Any] = literal(0.0)
    else:
        fts_rank = func.coalesce(func.ts_rank(search_vector, _tsquery(params.query)), 0.0)
        trgm_sim = func.greatest(
            func.coalesce(func.similarity(func.coalesce(trgm_text, ""), params.query), 0.0),
            0.0,
        )
    days = func.abs(func.extract("epoch", instance_start - params.now)) / literal(86400.0)
    recency = func.exp(literal(-1.0) * days / literal(RECENCY_HALFLIFE_DAYS))
    recency_fallback = CONTACT_RECENCY if kind == KIND_CONTACT else UNDATED_RECENCY
    recency = func.coalesce(recency, recency_fallback)
    type_weight = TYPE_WEIGHT[kind]
    return (
        literal(W_FTS) * fts_rank
        + literal(W_TRGM) * trgm_sim
        + literal(W_RECENCY) * recency
        + literal(W_TYPE) * literal(type_weight)
    ).label("score")


def _hit_columns(
    *,
    kind: str,
    resource_id: Any,
    collection_id: Any,
    uid: Any,
    summary: Any,
    snippet: Any,
    search_vector: Any,
    trgm_text: Any,
    instance_start: Any,
    status: Any,
    priority: Any,
    source_type: Any,
    params: SearchQuery,
) -> tuple[ColumnElement[Any], ...]:
    return (
        literal(kind).label("kind"),
        resource_id.label("resource_id"),
        collection_id.label("collection_id"),
        uid.label("uid"),
        summary.label("summary"),
        snippet,
        _score_expression(
            search_vector=search_vector,
            trgm_text=trgm_text,
            instance_start=instance_start,
            kind=kind,
            params=params,
        ),
        instance_start.label("instance_start"),
        status.label("status"),
        priority.label("priority"),
        source_type.label("source_type"),
    )


def _row_to_hit(row: Row[Any]) -> SearchHit:
    mapping = row._mapping
    snippet = mapping["snippet"]
    summary = mapping["summary"]
    extra: dict[str, object] = {}
    if mapping["status"] is not None:
        extra["status"] = mapping["status"]
    if mapping["priority"] is not None:
        extra["priority"] = int(mapping["priority"])
    if mapping["source_type"] is not None:
        extra["source_type"] = mapping["source_type"]
    return SearchHit(
        kind=str(mapping["kind"]),
        resource_id=int(mapping["resource_id"]),
        collection_id=int(mapping["collection_id"]),
        uid=None if mapping["uid"] is None else str(mapping["uid"]),
        summary=None if summary is None else str(summary),
        snippet=None if snippet is None or snippet == "" else str(snippet),
        score=float(mapping["score"]),
        instance_start=mapping["instance_start"],
        extra=extra,
    )
