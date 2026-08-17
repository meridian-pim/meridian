"""标签名归一化与 #tag 输入语法。"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TRAILING_TAG = re.compile(r"\s+#([^\s#]+)$")
_ONLY_TAG = re.compile(r"^#([^\s#]+)$")


@dataclass(frozen=True)
class TagRef:
    name: str
    display_name: str


def normalize_tag_name(raw: str) -> str:
    collapsed = "-".join(raw.strip().split())
    return collapsed.casefold()


def parse_categories(values: list[str]) -> list[TagRef]:
    seen: dict[str, TagRef] = {}
    for raw in values:
        name = normalize_tag_name(raw)
        if not name or name in seen:
            continue
        seen[name] = TagRef(name=name, display_name=raw.strip())
    return list(seen.values())


def extract_hashtags(text: str) -> tuple[str, list[str]]:
    """只解析出现在字符串末尾连续段的 #tag，不写入 SUMMARY。"""
    remaining = text.rstrip()
    tags: list[str] = []
    while remaining:
        match = _TRAILING_TAG.search(remaining)
        if match is None:
            only = _ONLY_TAG.fullmatch(remaining)
            if only is not None:
                tags.append(only.group(1))
                remaining = ""
            break
        tags.append(match.group(1))
        remaining = remaining[: match.start()].rstrip()
    tags.reverse()
    return remaining, tags
