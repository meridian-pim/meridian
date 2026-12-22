"""消费 Context 上的 search / live kind：校验前缀、按启用旗标查询。"""

from __future__ import annotations

import inspect
from collections.abc import Mapping, Sequence
from itertools import chain
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.logging import get_logger
from meridian.domain.search.schemas import PluginSearchHit, SearchQuery
from meridian.plugins.context import (
    SearchKindRegistration,
    plugin_is_enabled,
)
from meridian.plugins.errors import PluginStartupError
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.names import is_plugin_kind_for

log = get_logger(__name__)


def validate_loaded_plugin_kinds() -> None:
    """装配时再核一遍前缀。register 已校验；这里拦住直接改 Context 列表。"""
    for loaded in get_loaded_plugins().plugins.values():
        plugin_id = loaded.info.id
        try:
            kinds = chain(
                (item.kind for item in loaded.context.search_kinds), loaded.context.live_kinds
            )
            if any(not is_plugin_kind_for(kind, plugin_id) for kind in kinds):
                raise ValueError("插件 kind 不属于当前插件")
        except (Exception, SystemExit) as exc:
            raise PluginStartupError(
                "插件 search/live kind 校验失败，请检查插件命名空间。",
                stage="search_live",
                origin=loaded.info.origin,
                plugin_id=plugin_id,
            ) from exc


def enabled_search_registrations() -> list[tuple[str, SearchKindRegistration]]:
    rows: list[tuple[str, SearchKindRegistration]] = []
    for loaded in get_loaded_plugins().plugins.values():
        if not plugin_is_enabled(loaded.info.id):
            continue
        for item in loaded.context.search_kinds:
            rows.append((loaded.info.id, item))
    return rows


def enabled_search_kinds() -> frozenset[str]:
    return frozenset(item.kind for _, item in enabled_search_registrations())


async def enabled_search_kinds_for_user(session: AsyncSession, user_id: int) -> frozenset[str]:
    """返回当前用户可调用的插件搜索类型。"""
    return frozenset(item.kind for _, item in await _user_search_registrations(session, user_id))


async def _user_search_registrations(
    session: AsyncSession, user_id: int, *, wanted: frozenset[str] | None = None
) -> list[tuple[str, SearchKindRegistration]]:
    from meridian.domain.plugin_settings.service import PluginSettingsService

    registrations = [
        (plugin_id, item)
        for plugin_id, item in enabled_search_registrations()
        if wanted is None or item.kind in wanted
    ]
    if not registrations:
        return []
    enabled_ids = await PluginSettingsService().enabled_plugin_ids_for_user(session, user_id)
    return [(plugin_id, item) for plugin_id, item in registrations if plugin_id in enabled_ids]


def enabled_live_kinds() -> frozenset[str]:
    kinds: set[str] = set()
    for loaded in get_loaded_plugins().plugins.values():
        if not plugin_is_enabled(loaded.info.id):
            continue
        kinds.update(loaded.context.live_kinds)
    return frozenset(kinds)


async def run_plugin_search(
    session: AsyncSession,
    parsed: SearchQuery,
) -> list[PluginSearchHit]:
    """对已启用且出现在 ``parsed.plugin_kinds`` 里的回调取命中。单插件失败不拖垮整次搜索。"""
    wanted = parsed.plugin_kinds
    if not wanted:
        return []
    hits: list[PluginSearchHit] = []
    registrations = await _user_search_registrations(session, parsed.user_id, wanted=wanted)
    for plugin_id, registration in registrations:
        try:
            raw = await _invoke_query(registration.query, parsed, session)
        except Exception as exc:
            log.warning(
                "meridian.plugins.search_failed",
                plugin_id=plugin_id,
                kind=registration.kind,
                error=str(exc),
            )
            continue
        hits.extend(_coerce_hits(plugin_id, registration.kind, raw))
    return hits


async def _invoke_query(query: Any, parsed: SearchQuery, session: AsyncSession) -> Any:
    result = query(parsed, session)
    if inspect.isawaitable(result):
        return await result
    return result


def in_app_href(raw: object) -> str | None:
    """只接受单斜杠站内路径，拒绝 ``//evil`` 协议相对 URL。"""
    if raw is None:
        return None
    text = str(raw).strip()
    if (
        not text.startswith("/")
        or text.startswith("//")
        or "\\" in text
        or "://" in text
        or any(ch.isspace() for ch in text)
    ):
        return None
    return text


def _coerce_hits(plugin_id: str, kind: str, raw: object) -> list[PluginSearchHit]:
    items: Sequence[object] = raw if isinstance(raw, list | tuple) else (raw,)
    hits: list[PluginSearchHit] = []
    for item in items:
        hit = _coerce_hit(plugin_id, kind, item)
        if hit is not None:
            hits.append(hit)
    return hits


def _coerce_hit(plugin_id: str, kind: str, raw: object) -> PluginSearchHit | None:
    if isinstance(raw, PluginSearchHit):
        return PluginSearchHit(
            plugin_id=plugin_id,
            kind=kind,
            id=raw.id,
            title=raw.title,
            href=in_app_href(raw.href),
            snippet=raw.snippet,
            score=raw.score,
        )
    if not isinstance(raw, Mapping):
        return None
    ident = raw.get("id")
    if ident is None:
        return None
    title_raw = raw.get("title")
    if title_raw is None:
        title_raw = raw.get("summary")
    title = str(ident) if title_raw is None else str(title_raw)
    href_raw = raw.get("href")
    snippet_raw = raw.get("snippet")
    score_raw = raw.get("score", 0.0)
    score = 0.0
    if not isinstance(score_raw, bool) and isinstance(score_raw, int | float):
        score = float(score_raw)
    return PluginSearchHit(
        plugin_id=plugin_id,
        kind=kind,
        id=str(ident),
        title=title,
        href=in_app_href(href_raw),
        snippet=None if snippet_raw is None else str(snippet_raw),
        score=score,
    )
