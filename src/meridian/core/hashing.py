"""内容哈希与 ETag。

规则见 docs/05-core-mechanisms.md 第 1 节：

- ``content_hash`` = SHA-256(规范化后的字节)，基于**服务器最终保存的内容**计算，
  不是客户端提交的原始字节；
- ``etag`` 是 strong ETag，带引号，不加 ``W/`` 前缀。
"""

from __future__ import annotations

import hashlib

_ETAG_HEX_LENGTH = 32


def content_hash(data: bytes) -> str:
    """规范化字节的 SHA-256 十六进制摘要。

    调用方负责先做规范化（``formats/*/canonical.py``）。此处不做任何转换，
    以免规范化规则散落两处。
    """
    return hashlib.sha256(data).hexdigest()


def etag_for(hash_hex: str) -> str:
    """由 content_hash 生成 strong ETag。"""
    return f'"{hash_hex[:_ETAG_HEX_LENGTH]}"'


def parse_etag_list(header: str | None) -> list[str] | None:
    """解析 ``If-Match`` / ``If-None-Match`` 头。

    返回 ``None`` 表示头不存在；返回 ``["*"]`` 表示通配。
    弱比较前缀 ``W/`` 被剥离 —— 我们只发 strong ETag，
    但个别客户端会把收到的 ETag 加上 ``W/`` 再发回来。
    """
    if header is None:
        return None
    raw = header.strip()
    if raw == "*":
        return ["*"]
    tags = []
    for part in raw.split(","):
        tag = part.strip()
        if tag.startswith("W/"):
            tag = tag[2:]
        if tag:
            tags.append(tag)
    return tags
