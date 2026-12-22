"""程序化插件客户端 API Token 的签发、授权和校验。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.core.logging import get_logger
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import User
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.users.service import (
    UNSET,
    AccessTokenExpiration,
    UserService,
    resolve_access_token_expiration,
)
from meridian.plugins.context import PluginApiPermission
from meridian.plugins.loader import get_loaded_plugins

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedPluginApiToken:
    """签发结果；明文只在创建时返回一次。"""

    token_id: int
    user_id: int
    label: str
    token: str
    scopes: tuple[str, ...]
    created_at: datetime
    expires_at: datetime | None


@dataclass(frozen=True, slots=True)
class VerifiedPluginApiToken:
    """已验证凭据的最小身份与授权信息。"""

    token_id: int
    user_id: int
    label: str
    scopes: frozenset[str]


def plugin_api_token_prefix(token_id: int) -> str:
    """返回可展示但不含密钥的 Token 前缀。"""
    return f"mra_{token_id}"


def parse_plugin_api_token(token: str) -> tuple[int, str] | None:
    """解析 ``mra_<id>_<secret>``；格式错误时不暴露具体原因。"""
    parts = token.split("_", 2)
    if len(parts) != 3 or parts[0] != "mra" or not parts[2]:
        return None
    try:
        token_id = int(parts[1])
    except ValueError:
        return None
    if token_id <= 0:
        return None
    return token_id, parts[2]


def registered_plugin_api_permissions() -> list[PluginApiPermission]:
    """列出当前启用插件登记的 API 权限。"""
    registry = get_loaded_plugins()
    return [
        permission
        for plugin in registry.plugins.values()
        if plugin.context.is_enabled()
        for permission in plugin.context.api_permissions
    ]


async def user_plugin_api_permissions(
    session: AsyncSession, user_id: int
) -> list[PluginApiPermission]:
    """列出当前用户启用的插件权限，供令牌签发使用。"""
    permissions = registered_plugin_api_permissions()
    if not permissions:
        return []
    enabled = await PluginSettingsService().enabled_plugin_ids_for_user(session, user_id)
    return [permission for permission in permissions if permission.plugin_id in enabled]


class PluginApiTokenService:
    """管理按用户和 scope 隔离的程序化插件客户端凭据。"""

    def __init__(
        self,
        users: UserService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._users = users or UserService()
        self._clock = clock or get_clock()

    async def issue_for_user(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        label: str,
        scopes: list[str],
        expires_at: AccessTokenExpiration = UNSET,
    ) -> IssuedPluginApiToken:
        """为指定用户签发 API Token；写入仅 flush，不提交事务。"""
        user = await self._users.get_active(session, user_id)
        stripped_label = label.strip()
        if not stripped_label:
            raise InvalidPayloadError("label 不能为空")
        if not scopes or len(set(scopes)) != len(scopes):
            raise InvalidPayloadError("scopes 必须是非空且不重复的权限列表")
        registered_scopes = {
            item.scope for item in await user_plugin_api_permissions(session, user_id)
        }
        unknown_scopes = set(scopes) - registered_scopes
        if unknown_scopes:
            raise InvalidPayloadError(
                "包含未登记或所属插件未启用的权限",
                scopes=sorted(unknown_scopes),
            )
        now = self._clock.now()
        resolved_expiry = resolve_access_token_expiration(expires_at, now=now)

        secret = secrets.token_urlsafe(32)
        row = PluginApiToken(
            user_id=user.id,
            label=stripped_label,
            token_hash=_secret_digest(secret),
            scopes=sorted(scopes),
            expires_at=resolved_expiry,
            created_at=now,
        )
        session.add(row)
        await session.flush()
        log.info(
            "meridian.plugin_api_token.issued",
            token_id=row.id,
            user_id=user.id,
            scopes=row.scopes,
            expires_at=row.expires_at.isoformat() if row.expires_at else None,
        )
        return IssuedPluginApiToken(
            token_id=row.id,
            user_id=user.id,
            label=stripped_label,
            token=f"{plugin_api_token_prefix(row.id)}_{secret}",
            scopes=tuple(row.scopes),
            created_at=row.created_at,
            expires_at=row.expires_at,
        )

    async def list_page(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        include_revoked: bool = True,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[tuple[PluginApiToken, str]]:
        """按 ID 倒序列出凭据和用户名，不返回密钥摘要。"""
        stmt = (
            select(PluginApiToken, User.username)
            .join(User, User.id == PluginApiToken.user_id)
            .order_by(PluginApiToken.id.desc())
            .limit(max(1, min(limit, 100)))
        )
        if user_id is not None:
            stmt = stmt.where(PluginApiToken.user_id == user_id)
        if not include_revoked:
            stmt = stmt.where(PluginApiToken.revoked_at.is_(None))
        if before_id is not None:
            stmt = stmt.where(PluginApiToken.id < before_id)
        rows = (await session.execute(stmt)).all()
        return [(token, str(username)) for token, username in rows]

    async def revoke_by_id(
        self, session: AsyncSession, token_id: int, *, user_id: int | None = None
    ) -> PluginApiToken:
        """吊销指定 Token；已吊销或不存在时抛出 NotFoundError。"""
        row = await session.get(PluginApiToken, token_id)
        if row is None or row.revoked_at is not None or (user_id is not None and row.user_id != user_id):
            raise NotFoundError("插件 API Token 不存在", token_id=token_id)
        row.revoked_at = self._clock.now()
        await session.flush()
        log.info(
            "meridian.plugin_api_token.revoked",
            token_id=row.id,
            user_id=row.user_id,
        )
        return row

    async def verify(
        self,
        session: AsyncSession,
        token: str,
    ) -> VerifiedPluginApiToken | None:
        """验证 Token、过期时间和用户状态；每次请求都读取数据库以立即生效撤销。"""
        parsed = parse_plugin_api_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        row = await session.get(PluginApiToken, token_id)
        if row is None or row.revoked_at is not None:
            return None
        now = self._clock.now()
        if row.expires_at is not None and row.expires_at <= now:
            return None
        if not hmac.compare_digest(_secret_digest(secret), row.token_hash):
            return None
        try:
            user = await self._users.get_active(session, row.user_id)
        except NotFoundError:
            return None
        row.last_used_at = now
        await session.flush()
        log.debug(
            "meridian.plugin_api_token.verified",
            token_id=row.id,
            user_id=user.id,
        )
        return VerifiedPluginApiToken(
            token_id=row.id,
            user_id=user.id,
            label=row.label,
            scopes=frozenset(row.scopes),
        )

    async def is_active(
        self,
        session: AsyncSession,
        *,
        token_id: int,
        user_id: int,
    ) -> bool:
        """复查已认证凭据是否仍有效，不更新最后使用时间。"""
        row = await session.get(PluginApiToken, token_id)
        if row is None or row.user_id != user_id or row.revoked_at is not None:
            return False
        now = self._clock.now()
        if row.expires_at is not None and row.expires_at <= now:
            return False
        try:
            await self._users.get_active(session, user_id)
        except NotFoundError:
            return False
        return True


def _secret_digest(secret: str) -> str:
    """为高熵随机密钥计算固定长度摘要。"""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()
