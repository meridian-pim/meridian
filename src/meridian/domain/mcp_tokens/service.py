"""MCP Bearer token：签发、校验、吊销。

事务边界：调用方持有 session。写方法只 flush，不 commit。
明文 token 只在 ``issue`` 返回一次；库中只存 secret 的 argon2id。
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.core.passwords import hash_password, verify_password
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.user import User
from meridian.domain.mcp_tokens.repository import McpTokenRepository
from meridian.domain.mcp_tokens.schemas import (
    IssuedMcpToken,
    McpTokenInfo,
    VerifiedMcpToken,
    format_mcp_token,
    parse_mcp_token,
)
from meridian.domain.users.service import (
    UNSET,
    AccessTokenExpiration,
    UserService,
    lock_personal_credential,
    resolve_access_token_expiration,
)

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

    async def issue(
        self,
        session: AsyncSession,
        *,
        username: str,
        label: str,
        show_original: bool = False,
        expires_at: AccessTokenExpiration = UNSET,
    ) -> IssuedMcpToken:
        """签发一条 MCP token。明文只在返回值里出现一次。只 flush，不 commit。"""
        user = await self._users.get_by_username(session, username)
        return await self._issue(
            session,
            user=user,
            label=label,
            show_original=show_original,
            expires_at=expires_at,
        )

    async def issue_for_user(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        label: str,
        show_original: bool = False,
        scopes: list[str] | None = None,
        expires_at: AccessTokenExpiration = UNSET,
    ) -> IssuedMcpToken:
        """按 user_id 签发 MCP token。明文只在返回值里出现一次。只 flush。"""
        user = await self._users.get(session, user_id)
        return await self._issue(
            session,
            user=user,
            label=label,
            scopes=scopes,
            show_original=show_original,
            expires_at=expires_at,
        )

    async def rotate_for_user(
        self, session: AsyncSession, user_id: int, row_id: int, expected: int
    ) -> tuple[McpToken, str]:
        """原位替换密钥。其他进程在缓存命中时也复核数据库中的版本。"""
        row = await lock_personal_credential(
            session, McpToken, user_id, row_id, expected, rotating=True
        )
        secret = secrets.token_urlsafe(32)
        row.token_hash = await asyncio.to_thread(hash_password, secret)
        row.key_version += 1
        await session.flush()
        _invalidate_cache_for_token(row.id)
        return row, format_mcp_token(row.id, secret)

    async def _issue(
        self,
        session: AsyncSession,
        *,
        user: User,
        label: str,
        show_original: bool = False,
        scopes: list[str] | None = None,
        expires_at: AccessTokenExpiration = UNSET,
    ) -> IssuedMcpToken:
        stripped = label.strip()
        if not stripped:
            raise InvalidPayloadError("label 不能为空")
        secret = secrets.token_urlsafe(32)
        now = get_clock().now()
        resolved_expiry = resolve_access_token_expiration(expires_at, now=now)
        row = McpToken(
            user_id=user.id,
            label=stripped,
            token_hash=_PLACEHOLDER_HASH,
            scopes=scopes,
            show_original=show_original,
            created_at=now,
            expires_at=resolved_expiry,
        )
        await self._repo.add(session, row)
        row.token_hash = await asyncio.to_thread(hash_password, secret)
        await session.flush()
        return IssuedMcpToken(
            token_id=row.id,
            user_id=user.id,
            label=stripped,
            token=format_mcp_token(row.id, secret),
            created_at=row.created_at,
            expires_at=row.expires_at,
            show_original=row.show_original,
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
                expires_at=row.expires_at,
                show_original=row.show_original,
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

    async def revoke_by_id(self, session: AsyncSession, token_id: int) -> McpToken:
        """按 id 吊销。已吊销或不存在时抛 NotFoundError。只 flush。"""
        row = await self._repo.get(session, token_id)
        if row is None or row.revoked_at is not None:
            raise NotFoundError("MCP token 不存在", token_id=token_id)
        row.revoked_at = get_clock().now()
        await session.flush()
        _invalidate_cache_for_token(token_id)
        return row

    async def update_show_original(
        self,
        session: AsyncSession,
        token_id: int,
        *,
        show_original: bool,
        user_id: int | None = None,
    ) -> McpToken:
        """创建后改覆盖层视图开关。已吊销或不存在时抛 NotFoundError。只 flush。"""
        row = await session.scalar(
            select(McpToken)
            .where(McpToken.id == token_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            row is None
            or row.revoked_at is not None
            or (user_id is not None and row.user_id != user_id)
        ):
            raise NotFoundError("MCP token 不存在", token_id=token_id)
        row.scope_version += 1
        row.show_original = show_original
        await session.flush()
        _invalidate_cache_for_token(token_id)
        return row

    async def list_page(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        include_revoked: bool = True,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[tuple[McpToken, str]]:
        """跨用户列出 MCP token（含用户名）。一次 JOIN。不返回 token_hash。只查询。"""
        stmt = (
            select(McpToken, User.username)
            .join(User, User.id == McpToken.user_id)
            .order_by(McpToken.id.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(McpToken.user_id == user_id)
        if not include_revoked:
            stmt = stmt.where(McpToken.revoked_at.is_(None))
        if before_id is not None:
            stmt = stmt.where(McpToken.id < before_id)
        rows = (await session.execute(stmt)).all()
        return [(token, str(username)) for token, username in rows]

    async def verify(self, session: AsyncSession, token: str) -> VerifiedMcpToken | None:
        """校验明文 token。失败一律返回 None。缓存命中时不写 last_used_at。

        事务边界：缓存未命中且成功时会 ``touch``，只 flush，不 commit。
        """
        cached = _cache_get(token)
        if cached is not None:
            now = get_clock().now()
            row = await self._repo.get_active(session, cached.token_id, now=now)
            if row is None or row.key_version != cached.key_version:
                return None
            try:
                user = await self._users.active_profile(session, row.user_id)
            except NotFoundError:
                return None
            return VerifiedMcpToken(
                scope_version=row.scope_version,
                key_version=row.key_version,
                token_id=row.id,
                user_id=user.id,
                label=row.label,
                show_original=row.show_original,
            )
        parsed = parse_mcp_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        row = await self._repo.get_active(session, token_id, now=get_clock().now())
        if row is None:
            return None
        try:
            user = await self._users.active_profile(session, row.user_id)
        except NotFoundError:
            return None
        if not await asyncio.to_thread(verify_password, secret, row.token_hash):
            return None
        # 慢校验成功后再持锁复验，防止轮换期间把旧密钥缓存成新版本。
        active = await session.scalar(
            select(McpToken)
            .where(
                McpToken.id == row.id,
                McpToken.key_version == row.key_version,
                McpToken.revoked_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not active or (active.expires_at is not None and active.expires_at <= get_clock().now()):
            return None
        verified = VerifiedMcpToken(
            scope_version=row.scope_version,
            key_version=row.key_version,
            token_id=row.id,
            user_id=user.id,
            label=row.label,
            show_original=row.show_original,
        )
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
