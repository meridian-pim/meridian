"""CardDAV addressbook-query 过滤器（RFC 6352 §8.6 / §10.5）。

默认 ``test=anyof``，与 CalDAV calendar-query 的 ``allof`` 相反。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.webdav.xml import NS_CARDDAV, localname, namespace
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.contacts.service import ContactService
from meridian.domain.resources.repository import ResourceRepository
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.structure import VCard, VCardProp, unescape

_Test = Literal["allof", "anyof"]


@dataclass(frozen=True, slots=True)
class TextMatch:
    text: str
    collation: str
    negate: bool
    match_type: str


@dataclass(frozen=True, slots=True)
class ParamFilter:
    name: str
    is_not_defined: bool
    text_match: TextMatch | None


@dataclass(frozen=True, slots=True)
class PropFilter:
    name: str
    is_not_defined: bool
    test: _Test
    text_match: TextMatch | None
    param_filters: tuple[ParamFilter, ...]


@dataclass(frozen=True, slots=True)
class AddressbookFilter:
    test: _Test
    prop_filters: tuple[PropFilter, ...]


def parse_filter(root: etree._Element) -> AddressbookFilter:
    filter_el = None
    for child in _elements(root):
        if namespace(child) == NS_CARDDAV and localname(child) == "filter":
            filter_el = child
            break
    if filter_el is None:
        return AddressbookFilter(test="anyof", prop_filters=())
    props = tuple(
        parse_prop_filter(child)
        for child in _elements(filter_el)
        if namespace(child) == NS_CARDDAV and localname(child) == "prop-filter"
    )
    return AddressbookFilter(test=_test_attr(filter_el, "anyof"), prop_filters=props)


def parse_limit(root: etree._Element) -> int | None:
    for child in _elements(root):
        if namespace(child) != NS_CARDDAV or localname(child) != "limit":
            continue
        for inner in _elements(child):
            if namespace(inner) != NS_CARDDAV or localname(inner) != "nresults":
                continue
            raw = (inner.text or "").strip()
            try:
                value = int(raw)
            except ValueError as exc:
                raise InvalidPayloadError("nresults 无效", value=raw) from exc
            if value < 1:
                raise InvalidPayloadError("nresults 必须为正整数", value=raw)
            return value
        raise InvalidPayloadError("limit 缺少 nresults")
    return None


def parse_prop_filter(el: etree._Element) -> PropFilter:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("prop-filter 缺少 name")
    is_not_defined = False
    text_match: TextMatch | None = None
    param_filters: list[ParamFilter] = []
    for child in _elements(el):
        if namespace(child) != NS_CARDDAV:
            continue
        loc = localname(child)
        if loc == "is-not-defined":
            is_not_defined = True
        elif loc == "text-match":
            text_match = parse_text_match(child)
        elif loc == "param-filter":
            param_filters.append(parse_param_filter(child))
    return PropFilter(
        name=name,
        is_not_defined=is_not_defined,
        test=_test_attr(el, "anyof"),
        text_match=text_match,
        param_filters=tuple(param_filters),
    )


def parse_param_filter(el: etree._Element) -> ParamFilter:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("param-filter 缺少 name")
    is_not_defined = False
    text_match: TextMatch | None = None
    for child in _elements(el):
        if namespace(child) != NS_CARDDAV:
            continue
        loc = localname(child)
        if loc == "is-not-defined":
            is_not_defined = True
        elif loc == "text-match":
            text_match = parse_text_match(child)
    return ParamFilter(name=name, is_not_defined=is_not_defined, text_match=text_match)


def parse_text_match(el: etree._Element) -> TextMatch:
    collation = (el.get("collation") or "i;unicode-casemap").strip() or "i;unicode-casemap"
    negate = (el.get("negate-condition") or "no").strip().lower() == "yes"
    match_type = (el.get("match-type") or "contains").strip().lower() or "contains"
    return TextMatch(text=el.text or "", collation=collation, negate=negate, match_type=match_type)


async def find_matching_resources(
    session: Any,
    collection_id: int,
    filt: AddressbookFilter,
    *,
    runtime: RuntimeSettings,
) -> list[Any]:
    live = list(await ResourceRepository().list_live(session, collection_id))
    candidate_ids = await _projection_candidates(
        session, collection_id, filt, suffix_digits=runtime.contacts.phone_suffix_digits
    )
    if candidate_ids is not None:
        live = [resource for resource in live if resource.id in candidate_ids]
    matched: list[Any] = []
    for resource in live:
        try:
            parsed = parse_vcard(resource.raw_data)
        except InvalidPayloadError:
            continue
        if matches_filter(parsed.card, filt):
            matched.append(resource)
    return matched


async def _projection_candidates(
    session: Any, collection_id: int, filt: AddressbookFilter, *, suffix_digits: int
) -> set[int] | None:
    """当所有 prop-filter 都可走索引时，用 contact_index / emails / phones 缩小候选。

    无法索引的过滤条件返回 None，由调用方扫描 ``raw_vcard``。
    索引命中只是候选集，最终仍由 ``matches_filter`` 判定。
    """
    if not filt.prop_filters:
        return None
    contacts = ContactService()
    groups: list[set[int]] = []
    for prop_filter in filt.prop_filters:
        ids = await _index_ids_for_filter(
            contacts, session, collection_id, prop_filter, suffix_digits=suffix_digits
        )
        if ids is None:
            return None
        groups.append(ids)
    if filt.test == "allof":
        return set.intersection(*groups)
    return set.union(*groups)


async def _index_ids_for_filter(
    contacts: ContactService,
    session: Any,
    collection_id: int,
    filt: PropFilter,
    *,
    suffix_digits: int,
) -> set[int] | None:
    if filt.is_not_defined or filt.param_filters or filt.text_match is None:
        return None
    match = filt.text_match
    if match.negate:
        return None
    if filt.name in {"FN", "N", "NOTE", "ORG", "NICKNAME"}:
        if not match.text.strip():
            return None
        rows = await contacts.search(session, collection_id, match.text)
        return {row.resource_id for row in rows}
    if filt.name == "EMAIL" and match.match_type == "equals":
        rows = await contacts.find_by_email(session, collection_id, match.text)
        return {row.resource_id for row in rows}
    if filt.name == "TEL":
        rows = await contacts.match_phone_suffix(
            session, collection_id, match.text, suffix_digits=suffix_digits
        )
        return {row.resource_id for row in rows}
    return None


def matches_filter(card: VCard, filt: AddressbookFilter) -> bool:
    if not filt.prop_filters:
        return True
    hits = [matches_prop_filter(card, item) for item in filt.prop_filters]
    if filt.test == "allof":
        return all(hits)
    return any(hits)


def matches_prop_filter(card: VCard, filt: PropFilter) -> bool:
    props = card.get_all(filt.name)
    if filt.is_not_defined:
        return not props
    if not props:
        return False
    checks: list[bool] = []
    if filt.text_match is not None:
        checks.append(any(_text_matches(unescape(prop.value), filt.text_match) for prop in props))
    for param in filt.param_filters:
        checks.append(any(_match_param(prop, param) for prop in props))
    if not checks:
        return True
    if filt.test == "allof":
        return all(checks)
    return any(checks)


def _match_param(prop: VCardProp, filt: ParamFilter) -> bool:
    current = prop.param(filt.name)
    if filt.is_not_defined:
        return current is None
    if current is None:
        return False
    if filt.text_match is None:
        return True
    return _text_matches(unescape(current), filt.text_match)


def _text_matches(value: str, match: TextMatch) -> bool:
    needle = match.text
    haystack = value
    if match.collation.lower() != "i;octet":
        needle = needle.casefold()
        haystack = haystack.casefold()
    kind = match.match_type
    if kind == "equals":
        hit = haystack == needle
    elif kind == "starts-with":
        hit = haystack.startswith(needle)
    else:
        hit = needle in haystack
    return (not hit) if match.negate else hit


def _test_attr(el: etree._Element, default: _Test) -> _Test:
    raw = (el.get("test") or default).strip().lower()
    if raw not in {"allof", "anyof"}:
        raise InvalidPayloadError("filter test 必须是 allof 或 anyof", value=raw)
    return "allof" if raw == "allof" else "anyof"


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
