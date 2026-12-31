"""MCP token 明文格式与对外 dataclass。

明文：``mrd_<crockford_base32(id)>_<secret>``。
Crockford 字母表为 ``0123456789abcdefghjkmnpqrstvwxyz``（无填充、小写）。
secret 来自 ``secrets.token_urlsafe``，可能含 ``_`` / ``-``，因此用
``str.split("_", 2)`` 解析。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

_CROCKFORD_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
_CROCKFORD_DECODE = {char: index for index, char in enumerate(_CROCKFORD_ALPHABET)}


@dataclass(frozen=True)
class IssuedMcpToken:
    token_id: int
    user_id: int
    label: str
    token: str
    created_at: datetime
    expires_at: datetime | None
    show_original: bool


@dataclass(frozen=True)
class McpTokenInfo:
    token_id: int
    label: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    expires_at: datetime | None
    show_original: bool


@dataclass(frozen=True)
class VerifiedMcpToken:
    scope_version: int
    key_version: int
    token_id: int
    user_id: int
    label: str
    show_original: bool


def encode_crockford(value: int) -> str:
    """把非负整数编成无填充、小写的 Crockford Base32。"""
    if value < 0:
        msg = "crockford encode 需要非负整数"
        raise ValueError(msg)
    if value == 0:
        return "0"
    chars: list[str] = []
    current = value
    while current:
        current, remainder = divmod(current, 32)
        chars.append(_CROCKFORD_ALPHABET[remainder])
    return "".join(reversed(chars))


def decode_crockford(encoded: str) -> int:
    """解码无填充、小写的 Crockford Base32。非法字符或空串抛 ValueError。"""
    if not encoded:
        msg = "crockford 字符串为空"
        raise ValueError(msg)
    value = 0
    for char in encoded:
        digit = _CROCKFORD_DECODE.get(char)
        if digit is None:
            msg = "非法 crockford 字符"
            raise ValueError(msg)
        value = value * 32 + digit
    return value


def mcp_token_prefix(token_id: int) -> str:
    """明文 token 的非密钥前缀 ``mrd_<id>``，列表可展示、无法还原 secret。"""
    return f"mrd_{encode_crockford(token_id)}"


def format_mcp_token(token_id: int, secret: str) -> str:
    """拼明文 token。secret 原样拼接，不做编码。"""
    return f"{mcp_token_prefix(token_id)}_{secret}"


def parse_mcp_token(token: str) -> tuple[int, str] | None:
    """解析明文 token。格式不对时返回 None，不区分原因。"""
    parts = token.split("_", 2)
    if len(parts) != 3:
        return None
    prefix, id_b32, secret = parts
    if prefix != "mrd" or not id_b32 or not secret:
        return None
    try:
        token_id = decode_crockford(id_b32)
    except ValueError:
        return None
    return token_id, secret
