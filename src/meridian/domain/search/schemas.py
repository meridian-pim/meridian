"""搜索 DTO、权重与查询归一化（无 ORM）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from meridian.core.errors import InvalidPayloadError
from meridian.db.types import SourceType
from meridian.domain.contacts.schemas import parse_phone_suffix
from meridian.domain.tags.schemas import normalize_tag_name

KIND_EVENT = "event"
KIND_TASK = "task"
KIND_CONTACT = "contact"
KIND_TIME_RECORD = "time_record"
SEARCH_KIND_ORDER: tuple[str, ...] = (KIND_EVENT, KIND_TASK, KIND_CONTACT, KIND_TIME_RECORD)
type SearchOverlayState = Literal["none", "patch", "hide", "add"]
# 一等 kinds 封闭。插件 kind 走 ``plugin_kinds`` 旁路，不要写进本集合。
SEARCH_KINDS = frozenset(SEARCH_KIND_ORDER)

# score = w_fts * ts_rank(search_vector, query)
#       + w_trgm * greatest(trgm_similarity, 0)
#       + w_recency * recency
#       + w_type * type_weight
W_FTS = 1.0
W_TRGM = 0.8
W_RECENCY = 0.3
W_TYPE = 0.1
TYPE_WEIGHT: dict[str, float] = {
    KIND_EVENT: 1.0,
    KIND_TASK: 0.9,
    KIND_CONTACT: 0.8,
    KIND_TIME_RECORD: 0.7,
}
RECENCY_HALFLIFE_DAYS = 30.0
CONTACT_RECENCY = 0.5
UNDATED_RECENCY = 0.5

_SOURCE_VALUES = frozenset(item.value for item in SourceType)


@dataclass(frozen=True, slots=True)
class SearchHit:
    kind: str
    resource_id: int
    collection_id: int
    uid: str | None
    summary: str | None
    snippet: str | None
    score: float
    instance_start: datetime | None
    extra: dict[str, object] = field(default_factory=dict)
    overlay: SearchOverlayState = "none"
    overlay_hidden: bool = False


@dataclass(frozen=True, slots=True)
class PluginSearchHit:
    """插件搜索命中。与一等 SearchHit 分开，不进 ranking / items。"""

    plugin_id: str
    kind: str
    id: str
    title: str
    href: str | None = None
    snippet: str | None = None
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class SearchResult:
    events: list[SearchHit]
    tasks: list[SearchHit]
    contacts: list[SearchHit]
    time_records: list[SearchHit]
    next_cursor: dict[str, object] | None
    items: list[SearchHit] = field(default_factory=list)
    plugin_hits: list[PluginSearchHit] = field(default_factory=list)

    def by_kind(self) -> dict[str, list[SearchHit]]:
        return {
            KIND_EVENT: self.events,
            KIND_TASK: self.tasks,
            KIND_CONTACT: self.contacts,
            KIND_TIME_RECORD: self.time_records,
        }


@dataclass(frozen=True, slots=True)
class SearchQuery:
    user_id: int
    query: str | None
    kinds: frozenset[str]
    start: datetime | None
    end: datetime | None
    calendars: tuple[int, ...] | None
    addressbooks: tuple[int, ...] | None
    tags_any: tuple[str, ...]
    tags_all: tuple[str, ...]
    tags_not: tuple[str, ...]
    status: str | None
    priority: int | None
    priority_min: int | None
    priority_max: int | None
    source: str | None
    limit: int
    cursor_score: float | None
    cursor_id: int | None
    cursor_kind: str | None
    now: datetime
    phone_suffix: str | None
    plugin_kinds: frozenset[str] = field(default_factory=frozenset)
    apply_overlay: bool = True
    include_time_snapshots: bool = True
    statuses: tuple[str, ...] = ()
    priority_bands: tuple[str, ...] = ()

    @property
    def has_time_range(self) -> bool:
        return self.start is not None or self.end is not None

    @property
    def has_keyword(self) -> bool:
        return self.query is not None


def like_contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def resolve_kinds(kinds: set[str] | None) -> frozenset[str]:
    """只认一等四类。空或省略 = 全部一等。插件 kind 用 ``partition_search_kinds``。"""
    if kinds is None or len(kinds) == 0:
        return SEARCH_KINDS
    unknown = kinds - SEARCH_KINDS
    if unknown:
        raise InvalidPayloadError("非法 kinds", kinds=sorted(unknown))
    return frozenset(kinds)


def partition_search_kinds(
    kinds: set[str] | None,
    plugin_kinds: frozenset[str],
) -> tuple[frozenset[str], frozenset[str]]:
    """拆成一等 kinds 与已登记的插件 kinds。省略/空表示两边都搜。"""
    if kinds is None or len(kinds) == 0:
        return SEARCH_KINDS, plugin_kinds
    unknown = kinds - SEARCH_KINDS - plugin_kinds
    if unknown:
        raise InvalidPayloadError("非法 kinds", kinds=sorted(unknown))
    return frozenset(kinds & SEARCH_KINDS), frozenset(kinds & plugin_kinds)


def parse_search_cursor(cursor: dict[str, object] | None) -> tuple[float, int, str | None] | None:
    if cursor is None:
        return None
    score = cursor.get("score")
    resource_id = cursor.get("resource_id")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise InvalidPayloadError("非法 cursor")
    if isinstance(resource_id, bool) or not isinstance(resource_id, int):
        raise InvalidPayloadError("非法 cursor")
    kind = cursor.get("kind")
    if kind is not None and not isinstance(kind, str):
        raise InvalidPayloadError("非法 cursor")
    return float(score), resource_id, kind


def cursor_payload(hit: SearchHit) -> dict[str, object]:
    return {"score": hit.score, "resource_id": hit.resource_id, "kind": hit.kind}


def search_hit_public_id(hit: SearchHit) -> int | str:
    """overlay-add 没有 dav 行时与事件列表一样用 ``uid:``。"""
    if hit.resource_id > 0:
        return hit.resource_id
    if hit.uid:
        return f"uid:{hit.uid}"
    return hit.resource_id


def normalize_query_text(query: str | None) -> str | None:
    if query is None:
        return None
    stripped = query.strip()
    return stripped or None


def normalize_tag_names(names: list[str] | None) -> tuple[str, ...]:
    if not names:
        return ()
    seen: list[str] = []
    for raw in names:
        name = normalize_tag_name(raw)
        if not name or name in seen:
            continue
        seen.append(name)
    return tuple(seen)


def phone_suffix_from_query(query: str | None, *, suffix_digits: int) -> str | None:
    if query is None:
        return None
    parsed = parse_phone_suffix(query, suffix_digits=suffix_digits)
    if parsed is None:
        return None
    return parsed.digits


def _aware(name: str, value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise InvalidPayloadError(f"{name} 必须是 aware datetime", field=name)
    return value


def build_search_query(
    *,
    user_id: int,
    query: str | None,
    kinds: set[str] | None,
    start: datetime | None,
    end: datetime | None,
    calendars: list[int] | None,
    addressbooks: list[int] | None,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    tags_not: list[str] | None,
    status: str | None,
    priority: int | None,
    priority_min: int | None = None,
    priority_max: int | None = None,
    source: str | None,
    limit: int,
    cursor: dict[str, object] | None,
    now: datetime,
    phone_suffix_digits: int,
    plugin_kinds: frozenset[str] | None = None,
    apply_overlay: bool = True,
    statuses: list[str] | None = None,
    priority_bands: list[str] | None = None,
) -> SearchQuery:
    if limit < 1:
        raise InvalidPayloadError("limit 必须为正整数", limit=limit)
    start_at = _aware("start", start)
    end_at = _aware("end", end)
    if start_at is not None and end_at is not None and start_at >= end_at:
        raise InvalidPayloadError("start 必须早于 end")
    source_value = source.strip() if source is not None else None
    if source_value == "":
        source_value = None
    if source_value is not None and source_value not in _SOURCE_VALUES:
        raise InvalidPayloadError("非法 source", source=source)
    text = normalize_query_text(query)
    parsed_cursor = parse_search_cursor(cursor)
    status_value = status.strip() if status is not None else None
    if status_value == "":
        status_value = None
    first_party, requested_plugin = partition_search_kinds(
        kinds, plugin_kinds if plugin_kinds is not None else frozenset()
    )
    return SearchQuery(
        user_id=user_id,
        query=text,
        kinds=first_party,
        start=start_at,
        end=end_at,
        calendars=tuple(calendars) if calendars is not None else None,
        addressbooks=tuple(addressbooks) if addressbooks is not None else None,
        tags_any=normalize_tag_names(tags_any),
        tags_all=normalize_tag_names(tags_all),
        tags_not=normalize_tag_names(tags_not),
        status=status_value,
        priority=priority,
        priority_min=priority_min,
        priority_max=priority_max,
        source=source_value,
        limit=limit,
        cursor_score=None if parsed_cursor is None else parsed_cursor[0],
        cursor_id=None if parsed_cursor is None else parsed_cursor[1],
        cursor_kind=None if parsed_cursor is None else parsed_cursor[2],
        now=now,
        phone_suffix=phone_suffix_from_query(text, suffix_digits=phone_suffix_digits),
        plugin_kinds=requested_plugin,
        apply_overlay=apply_overlay,
        statuses=tuple(dict.fromkeys(value.strip() for value in (statuses or []) if value.strip())),
        priority_bands=tuple(
            dict.fromkeys(
                value
                for value in (priority_bands or [])
                if value in {"high", "medium", "low", "none"}
            )
        ),
    )
