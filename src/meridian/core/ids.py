"""UID、href、collection slug 的生成与校验。

- UID：iCalendar / vCard 的稳定标识，用 UUID4 文本。
- href：集合内文件名，URL 段，一旦分配不再改。
- slug：collection URL 段，``[a-z0-9][a-z0-9-]*``，与显示名分离。
"""

from __future__ import annotations

import re
import unicodedata
import uuid

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_HREF_RE = re.compile(r"^[A-Za-z0-9._-]+\.(ics|vcf)$")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def new_uid() -> str:
    """生成 iCalendar / vCard UID。"""
    return str(uuid.uuid4())


def new_href(*, addressbook: bool = False) -> str:
    """生成集合内资源文件名。"""
    ext = "vcf" if addressbook else "ics"
    return f"{uuid.uuid4().hex}.{ext}"


def new_rest_href(*, addressbook: bool = False) -> str:
    """REST / MCP 创建资源时的 href：uuid4 hex 前 16 位（见 docs/04-url-namespace.md）。"""
    ext = "vcf" if addressbook else "ics"
    href = f"{uuid.uuid4().hex[:16]}.{ext}"
    if not is_valid_href(href):
        msg = f"generated href is invalid: {href}"
        raise RuntimeError(msg)
    return href


def is_valid_href(href: str) -> bool:
    if not href or "/" in href or ".." in href:
        return False
    return _HREF_RE.fullmatch(href) is not None


def is_valid_slug(slug: str) -> bool:
    if not slug or ".." in slug or len(slug) > 64:
        return False
    return _SLUG_RE.fullmatch(slug) is not None


def slugify(name: str, *, fallback: str = "collection") -> str:
    """把显示名压成合法 slug。空结果时用 fallback。"""
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = _NON_ALNUM.sub("-", normalized.casefold()).strip("-")
    if not slug or not is_valid_slug(slug):
        return fallback
    return slug[:64].strip("-") or fallback
