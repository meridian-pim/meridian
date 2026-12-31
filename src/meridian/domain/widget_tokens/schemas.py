"""Widget token 明文格式、CIDR 白名单与对外 dataclass。

明文：``wdg_<crockford_base32(id)>_<secret>``。
Crockford 字母表与编解码与 MCP token 相同。
secret 来自 ``secrets.token_urlsafe``，可能含 ``_`` / ``-``，因此用
``str.split("_", 2)`` 解析。
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from datetime import datetime

from meridian.core.errors import InvalidPayloadError
from meridian.domain.mcp_tokens.schemas import decode_crockford, encode_crockford


@dataclass(frozen=True)
class IssuedWidgetToken:
    token_id: int
    user_id: int
    label: str
    token: str
    allowed_cidrs: str
    created_at: datetime
    expires_at: datetime | None


@dataclass(frozen=True)
class WidgetTokenInfo:
    token_id: int
    label: str
    allowed_cidrs: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    expires_at: datetime | None


@dataclass(frozen=True)
class VerifiedWidgetToken:
    key_version: int
    token_id: int
    user_id: int
    label: str
    allowed_cidrs: str
    expires_at: datetime | None


def widget_token_prefix(token_id: int) -> str:
    """明文 token 的非密钥前缀 ``wdg_<id>``，列表可展示、无法还原 secret。"""
    return f"wdg_{encode_crockford(token_id)}"


def format_widget_token(token_id: int, secret: str) -> str:
    """拼明文 token。secret 原样拼接，不做编码。"""
    return f"{widget_token_prefix(token_id)}_{secret}"


def parse_widget_token(token: str) -> tuple[int, str] | None:
    """解析明文 token。格式不对时返回 None，不区分原因。"""
    parts = token.split("_", 2)
    if len(parts) != 3:
        return None
    prefix, id_b32, secret = parts
    if prefix != "wdg" or not id_b32 or not secret:
        return None
    try:
        token_id = decode_crockford(id_b32)
    except ValueError:
        return None
    return token_id, secret


def normalize_allowed_cidrs(raw: str | None) -> str:
    """把逗号分隔的 CIDR / 主机地址规范成 ``a.b.c.d/n,...``。空串表示不限制。"""
    if raw is None:
        return ""
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not parts:
        return ""
    networks: list[str] = []
    for part in parts:
        try:
            network = ipaddress.ip_network(part, strict=False)
        except ValueError as exc:
            raise InvalidPayloadError("非法 CIDR", cidr=part) from exc
        networks.append(str(network))
    return ",".join(networks)


def client_ip_allowed(allowed_cidrs: str, client_ip: str | None) -> bool:
    """空白名单允许任意 IP（含未知客户端地址）。非空则必须命中其中一个网段。"""
    parts = [part.strip() for part in allowed_cidrs.split(",") if part.strip()]
    if not parts:
        return True
    if client_ip is None:
        return False
    try:
        address = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    for part in parts:
        try:
            network = ipaddress.ip_network(part, strict=False)
        except ValueError:
            return False
        if address in network:
            return True
    return False
