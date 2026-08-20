"""搜索框紧凑语法 → SearchService 已有的结构化参数。

未知前缀、畸形日期一律当作字面全文，不报错、不丢词。本模块无 IO。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from meridian.domain.tags.schemas import normalize_tag_name

_PREFIX = re.compile(r"(before|after|is):", re.IGNORECASE)
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_STATUS_ALIASES = {
    "done": "COMPLETED",
    "todo": "NEEDS-ACTION",
}


@dataclass(frozen=True, slots=True)
class SearchSyntax:
    """从 ``q`` 编译出的过滤器。``query`` 是去掉过滤器后的全文（含引号短语）。"""

    query: str | None
    tags_any: tuple[str, ...]
    after: date | None
    before: date | None
    status: str | None


def parse_search_syntax(raw: str | None) -> SearchSyntax:
    """把用户输入编译成 tag / 日期 / 状态过滤器与全文词。

    语法：

    - ``#tag`` → ``tags_any``
    - ``before:YYYY-MM-DD`` / ``after:YYYY-MM-DD`` → 日期上/下界
    - ``is:done`` / ``is:todo`` → ``STATUS``
    - 裸词 → 全文
    - ``"exact phrase"`` → 保留引号的短语（交给 ``websearch_to_tsquery``）

    ``foo:bar`` 等未知前缀、无法解析的日期原样进入全文。
    """
    if raw is None:
        return _empty()
    text = raw.strip()
    if not text:
        return _empty()

    tags: list[str] = []
    terms: list[str] = []
    after: date | None = None
    before: date | None = None
    status: str | None = None

    index = 0
    length = len(text)
    while index < length:
        if text[index].isspace():
            index += 1
            continue
        if text[index] == '"':
            quoted, index = _read_quoted(text, index)
            terms.append(quoted)
            continue
        if text[index] == "#" and index + 1 < length and not text[index + 1].isspace():
            tag_token, index = _read_token(text, index + 1)
            name = normalize_tag_name(tag_token)
            if name:
                if name not in tags:
                    tags.append(name)
            else:
                terms.append(f"#{tag_token}")
            continue
        match = _PREFIX.match(text, index)
        if match is not None:
            kind = match.group(1).casefold()
            value_start = match.end()
            value, consumed = _read_prefix_value(text, value_start)
            if value is None:
                token, index = _read_token(text, index)
                terms.append(token)
                continue
            applied, fallback = _apply_prefix(kind, value)
            if applied == "after":
                after = fallback if isinstance(fallback, date) else after
            elif applied == "before":
                before = fallback if isinstance(fallback, date) else before
            elif applied == "status":
                status = fallback if isinstance(fallback, str) else status
            else:
                terms.append(f"{kind}:{value}")
            index = consumed
            continue
        token, index = _read_token(text, index)
        if token:
            terms.append(token)

    query = " ".join(terms).strip() or None
    return SearchSyntax(
        query=query,
        tags_any=tuple(tags),
        after=after,
        before=before,
        status=status,
    )


def _empty() -> SearchSyntax:
    return SearchSyntax(query=None, tags_any=(), after=None, before=None, status=None)


def _read_quoted(text: str, start: int) -> tuple[str, int]:
    """读一个双引号短语；未闭合则把余下全部当字面量。"""
    index = start + 1
    escaped = False
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            return text[start : index + 1], index + 1
        index += 1
    return text[start:], len(text)


def _read_token(text: str, start: int) -> tuple[str, int]:
    index = start
    while index < len(text) and not text[index].isspace():
        index += 1
    return text[start:index], index


def _read_prefix_value(text: str, start: int) -> tuple[str | None, int]:
    index = start
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text):
        return None, index
    if text[index] == '"':
        quoted, end = _read_quoted(text, index)
        if len(quoted) >= 2 and quoted.endswith('"'):
            return quoted[1:-1], end
        return quoted.lstrip('"'), end
    token, end = _read_token(text, index)
    if not token:
        return None, end
    return token, end


def _apply_prefix(kind: str, value: str) -> tuple[str | None, date | str | None]:
    if kind in {"before", "after"}:
        parsed = _parse_iso_date(value)
        if parsed is None:
            return None, None
        return kind, parsed
    if kind == "is":
        mapped = _STATUS_ALIASES.get(value.strip().casefold())
        if mapped is None:
            return None, None
        return "status", mapped
    return None, None


def _parse_iso_date(value: str) -> date | None:
    match = _ISO_DATE.fullmatch(value.strip())
    if match is None:
        return None
    year, month, day = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    try:
        return date(year, month, day)
    except ValueError:
        return None
