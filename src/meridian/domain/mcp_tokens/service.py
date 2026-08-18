"""MCP Bearer token：签发、校验、吊销。

事务边界：调用方持有 session。写方法只 flush，不 commit。
明文 token 只在 ``issue`` 返回一次；库中只存 secret 的 argon2id。
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import NotFoundError
from meridian.core.passwords import hash_password, verify_password
from meridian.db.models.mcp_token import McpToken
from meridian.domain.mcp_tokens.repository import McpTokenRepository
from meridian.domain.mcp_tokens.schemas import (
    IssuedMcpToken,
    McpTokenInfo,
    VerifiedMcpToken,
    format_mcp_token,
    parse_mcp_token,
)
from meridian.domain.users.service import UserService

_PLACEHOLDER_HASH = "unset"
_CACHE_TTL_SECONDS = 60.0

_verify_cache: dict[str, tuple[float, VerifiedMcpToken]] = {}


def reset_mcp_token_cache() -> None:
    """清空进程内 verify 缓存。测试在用例之间调用。"""
    _verify_cache.clear()


def _cache_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _cache_get(token: str) -> VerifiedMcpToken | None:
    key = _cache_key(token)
    entry = _verify_cache.get(key)
    if entry is None:
        return None
    expires_monotonic, verified = entry
    if time.monotonic() >= expires_monotonic:
        del _verify_cache[key]
        return None
    return verified


def _cache_put(token: str, verified: VerifiedMcpToken) -> None:
    _verify_cache[_cache_key(token)] = (time.monotonic() + _CACHE_TTL_SECONDS, verified)


def _invalidate_cache_for_token(token_id: int) -> None:
    stale = [key for key, (_, verified) in _verify_cache.items() if verified.token_id == token_id]
    for key in stale:
        del _verify_cache[key]


class McpTokenService:
    def __init__(self, users: UserService | None = None) -> None:
        self._users = users or UserService()
        self._repo = McpTokenRepository()

    async def issue(self, session: AsyncSession, *, username: str, label: str) -> IssuedMcpToken:
        """签发一条 MCP token。明文只在返回值里出现一次。只 flush，不 commit。"""
        user = await self._users.get_by_username(session, username)
        secret = secrets.token_urlsafe(32)
        row = McpToken(
            user_id=user.id,
            label=label,
            token_hash=_PLACEHOLDER_HASH,
            created_at=get_clock().now(),
        )
        await self._repo.add(session, row)
        row.token_hash = await asyncio.to_thread(hash_password, secret)
        await session.flush()
        return IssuedMcpToken(
            token_id=row.id,
            label=label,
            token=format_mcp_token(row.id, secret),
        )

    async def list_for_user(self, session: AsyncSession, *, username: str) -> list[McpTokenInfo]:
        """列出该用户全部 MCP token（含已吊销），新的在前。不写库。"""
        user = await self._users.get_by_username(session, username)
        rows = await self._repo.list_for_user(session, user.id)
        return [
            McpTokenInfo(
                token_id=row.id,
                label=row.label,
                created_at=row.created_at,
                last_used_at=row.last_used_at,
                revoked_at=row.revoked_at,
            )
            for row in rows
        ]

    async def revoke(self, session: AsyncSession, *, username: str, token_id: int) -> None:
        """吊销指定 token。已吊销或不存在时抛 NotFoundError。只 flush，不 commit。"""
        user = await self._users.get_by_username(session, username)
        row = await self._repo.get(session, token_id)
        if row is None or row.user_id != user.id or row.revoked_at is not None:
            raise NotFoundError("MCP token 不存在", token_id=token_id)
        row.revoked_at = get_clock().now()
        await session.flush()
        _invalidate_cache_for_token(token_id)

    async def verify(self, session: AsyncSession, token: str) -> VerifiedMcpToken | None:
        """校验明文 token。失败一律返回 None。缓存命中时不写 last_used_at。

        事务边界：缓存未命中且成功时会 ``touch``，只 flush，不 commit。
        """
        cached = _cache_get(token)
        if cached is not None:
            return cached
        parsed = parse_mcp_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        row = await self._repo.get_active(session, token_id)
        if row is None:
            return None
        try:
            user = await self._users.get_active(session, row.user_id)
        except NotFoundError:
            return None
        if not await asyncio.to_thread(verify_password, secret, row.token_hash):
            return None
        verified = VerifiedMcpToken(token_id=row.id, user_id=user.id, label=row.label)
        _cache_put(token, verified)
        await self.touch(session, row.id)
        return verified

    async def touch(
        self,
        session: AsyncSession,
        token_id: int,
        *,
        clock: Clock | None = None,
    ) -> None:
        """更新 ``last_used_at``。只 flush，不 commit。行不存在时静默返回。"""
        row = await self._repo.get(session, token_id)
        if row is None:
            return
        row.last_used_at = (clock or get_clock()).now()
        await session.flush()
